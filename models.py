from datetime import date, datetime
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

# Shared SQLAlchemy database object
db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    # Enable foreign key checks in SQLite on every connection.
    # (Skipped for Postgres etc., which enforce foreign keys natively.)
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


class User(UserMixin, db.Model):
    """Stores login credentials and role for Admin, Examiner, and Student."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # admin, examiner, student
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    # One-to-one profiles (for students and examiners)
    student_profile = db.relationship(
        "StudentProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    examiner_profile = db.relationship(
        "ExaminerProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def set_password(self, password):
        # Store a salted hash instead of plain text
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"


class StudentProfile(db.Model):
    """Extra academic and contact details for a Student user."""

    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    roll_number = db.Column(db.String(50), unique=True, nullable=False)
    department = db.Column(db.String(100), nullable=True)
    contact = db.Column(db.String(50), nullable=True)

    user = db.relationship("User", back_populates="student_profile")
    bookings = db.relationship(
        "Booking", back_populates="student", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<StudentProfile {self.roll_number}>"


class ExaminerProfile(db.Model):
    """Faculty profile and Admin approval status for an Examiner user."""

    __tablename__ = "examiner_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    name = db.Column(db.String(120), nullable=False)
    contact = db.Column(db.String(50), nullable=True)
    department = db.Column(db.String(100), nullable=True)
    # Status values: pending, approved, deactivated
    status = db.Column(db.String(20), default="pending", nullable=False)

    user = db.relationship("User", back_populates="examiner_profile")
    assigned_exams = db.relationship(
        "ExamExaminer", back_populates="examiner", cascade="all, delete-orphan"
    )
    slots = db.relationship(
        "Slot", back_populates="examiner", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<ExaminerProfile {self.name} ({self.status})>"


class Course(db.Model):
    """Academic course under which examinations are conducted."""

    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    course_code = db.Column(db.String(30), unique=True, nullable=False)
    course_name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default="Active", nullable=False)

    examinations = db.relationship(
        "Examination", back_populates="course", cascade="all, delete-orphan"
    )

    @property
    def has_bookings_or_results(self):
        return any(exam.has_bookings_or_results for exam in self.examinations)

    def __repr__(self):
        return f"<Course {self.course_code}>"


class Examination(db.Model):
    """Examination belonging to a course with slot-creation and booking timelines."""

    __tablename__ = "examinations"

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    exam_name = db.Column(db.String(150), nullable=False)
    # Type values: Viva, Practical, Project Demo, Assessment
    exam_type = db.Column(db.String(30), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    max_marks = db.Column(db.Integer, nullable=False)

    # Timeline dates set by Admin
    slot_creation_start = db.Column(db.Date, nullable=False)
    slot_creation_end = db.Column(db.Date, nullable=False)
    booking_start = db.Column(db.Date, nullable=False)
    booking_end = db.Column(db.Date, nullable=False)

    # Status values: Draft, Slot Creation, Booking Open, Closed, Completed
    status = db.Column(db.String(30), default="Draft", nullable=False)
    # Controls when students can view evaluation marks and remarks
    results_published = db.Column(db.Boolean, default=False, nullable=False)

    course = db.relationship("Course", back_populates="examinations")
    exam_examiners = db.relationship(
        "ExamExaminer", back_populates="examination", cascade="all, delete-orphan"
    )
    rubrics = db.relationship(
        "Rubric", back_populates="examination", cascade="all, delete-orphan"
    )
    slots = db.relationship(
        "Slot", back_populates="examination", cascade="all, delete-orphan"
    )

    @property
    def active_rubrics(self):
        return [r for r in self.rubrics if r.is_active]

    @property
    def active_rubrics_weightage(self):
        return round(sum((r.weightage or 0) for r in self.active_rubrics), 2)

    @property
    def has_bookings_or_results(self):
        # True if any slot in this exam has a booking or an evaluation result
        for slot in self.slots:
            if slot.bookings:
                return True
        return False

    def is_slot_creation_open(self, today=None):
        """Slot creation is allowed only when status is Slot Creation AND today is in range."""
        today = today or date.today()
        return (
            self.status == "Slot Creation"
            and self.slot_creation_start <= today <= self.slot_creation_end
        )

    def is_booking_open(self, today=None):
        """Student booking is allowed only when status is Booking Open AND today is in range."""
        today = today or date.today()
        return (
            self.status == "Booking Open"
            and self.booking_start <= today <= self.booking_end
        )

    def can_modify_slots(self, today=None):
        """Examiners can edit/remove slots only before student booking starts."""
        today = today or date.today()
        return (
            today < self.booking_start
            and self.status not in ("Booking Open", "Completed")
        )

    def compute_final_score(self, marks_by_rubric_id):
        """Calculate weighted final score: sum((marks / criterion_max) * (weightage / 100)) * exam_max_marks."""
        weighted_ratio = 0.0
        for rubric in self.active_rubrics:
            if rubric.max_marks and rubric.weightage:
                marks = float(marks_by_rubric_id.get(rubric.id, 0.0))
                weighted_ratio += (marks / rubric.max_marks) * (rubric.weightage / 100.0)
        return round(weighted_ratio * self.max_marks, 2)

    def __repr__(self):
        return f"<Examination {self.exam_name} ({self.status})>"


class ExamExaminer(db.Model):
    """Maps which examiners are assigned to which examination."""

    __tablename__ = "exam_examiners"

    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(
        db.Integer, db.ForeignKey("examinations.id"), nullable=False
    )
    examiner_id = db.Column(
        db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False
    )
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("examination_id", "examiner_id", name="uq_exam_examiner"),
    )

    examination = db.relationship("Examination", back_populates="exam_examiners")
    examiner = db.relationship("ExaminerProfile", back_populates="assigned_exams")

    def __repr__(self):
        return f"<ExamExaminer exam={self.examination_id} examiner={self.examiner_id}>"


class Rubric(db.Model):
    """Evaluation criterion defined by Admin for an examination."""

    __tablename__ = "examination_rubrics"

    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(
        db.Integer, db.ForeignKey("examinations.id"), nullable=False
    )
    criterion_name = db.Column(db.String(150), nullable=False)
    max_marks = db.Column(db.Integer, nullable=False)
    weightage = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    examination = db.relationship("Examination", back_populates="rubrics")
    scores = db.relationship(
        "EvaluationScore", back_populates="rubric", cascade="all, delete-orphan"
    )

    @property
    def has_bookings_or_results(self):
        # Preserve rubric if it already has scores or its exam already has bookings
        return bool(self.scores) or self.examination.has_bookings_or_results

    def __repr__(self):
        return f"<Rubric {self.criterion_name}>"


class Slot(db.Model):
    """Time slot created by an examiner for a specific examination."""

    __tablename__ = "examination_slots"

    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(
        db.Integer, db.ForeignKey("examinations.id"), nullable=False
    )
    examiner_id = db.Column(
        db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False
    )
    slot_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    # Status values: Available, Full, Cancelled, Completed
    status = db.Column(db.String(20), default="Available", nullable=False)

    examination = db.relationship("Examination", back_populates="slots")
    examiner = db.relationship("ExaminerProfile", back_populates="slots")
    bookings = db.relationship(
        "Booking", back_populates="slot", cascade="all, delete-orphan"
    )

    @property
    def active_bookings_count(self):
        # Count bookings that occupy a seat (exclude Cancelled bookings)
        return sum(1 for b in self.bookings if b.status in ("Booked", "Completed"))

    @property
    def available_seats(self):
        # Calculated dynamically instead of storing in the database
        return max(0, self.capacity - self.active_bookings_count)

    def __repr__(self):
        return f"<Slot {self.slot_date} {self.start_time}-{self.end_time}>"


class Booking(db.Model):
    """Record of a student booking an examination slot."""

    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student_profiles.id"), nullable=False
    )
    slot_id = db.Column(
        db.Integer, db.ForeignKey("examination_slots.id"), nullable=False
    )
    booking_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # Status values: Booked, Cancelled, Completed
    status = db.Column(db.String(20), default="Booked", nullable=False)

    student = db.relationship("StudentProfile", back_populates="bookings")
    slot = db.relationship("Slot", back_populates="bookings")
    evaluation = db.relationship(
        "Evaluation",
        back_populates="booking",
        uselist=False,
        cascade="all, delete-orphan",
    )
    changes = db.relationship(
        "BookingChange", back_populates="booking", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Booking id={self.id} student={self.student_id} status={self.status}>"


class BookingChange(db.Model):
    """Audit log recording slot reschedules or examiner changes made by Admin."""

    __tablename__ = "booking_changes"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False)
    old_slot_id = db.Column(
        db.Integer, db.ForeignKey("examination_slots.id"), nullable=False
    )
    new_slot_id = db.Column(
        db.Integer, db.ForeignKey("examination_slots.id"), nullable=False
    )
    old_examiner_id = db.Column(
        db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False
    )
    new_examiner_id = db.Column(
        db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False
    )
    changed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    changed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    reason = db.Column(db.String(255), nullable=True)

    booking = db.relationship("Booking", back_populates="changes")
    old_slot = db.relationship("Slot", foreign_keys=[old_slot_id])
    new_slot = db.relationship("Slot", foreign_keys=[new_slot_id])
    old_examiner = db.relationship("ExaminerProfile", foreign_keys=[old_examiner_id])
    new_examiner = db.relationship("ExaminerProfile", foreign_keys=[new_examiner_id])
    changed_by_user = db.relationship("User", foreign_keys=[changed_by])

    def __repr__(self):
        return f"<BookingChange booking={self.booking_id} at={self.changed_at}>"


class Evaluation(db.Model):
    """Overall evaluation and remarks submitted by an examiner for a booking."""

    __tablename__ = "evaluations"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id"), unique=True, nullable=False
    )
    examiner_id = db.Column(
        db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False
    )
    total_marks = db.Column(db.Float, default=0.0, nullable=False)
    remarks = db.Column(db.Text, nullable=True)
    evaluated_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    booking = db.relationship("Booking", back_populates="evaluation")
    examiner = db.relationship("ExaminerProfile")
    scores = db.relationship(
        "EvaluationScore", back_populates="evaluation", cascade="all, delete-orphan"
    )

    @property
    def published(self):
        # Result visibility is controlled centrally on Examination.results_published
        return self.booking.slot.examination.results_published

    def __repr__(self):
        return f"<Evaluation booking={self.booking_id} total={self.total_marks}>"


class EvaluationScore(db.Model):
    """Marks awarded for one rubric criterion inside an evaluation."""

    __tablename__ = "evaluation_scores"

    id = db.Column(db.Integer, primary_key=True)
    evaluation_id = db.Column(
        db.Integer, db.ForeignKey("evaluations.id"), nullable=False
    )
    rubric_id = db.Column(
        db.Integer, db.ForeignKey("examination_rubrics.id"), nullable=False
    )
    marks_awarded = db.Column(db.Float, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("evaluation_id", "rubric_id", name="uq_eval_rubric"),
    )

    evaluation = db.relationship("Evaluation", back_populates="scores")
    rubric = db.relationship("Rubric", back_populates="scores")

    def __repr__(self):
        return f"<EvaluationScore eval={self.evaluation_id} rubric={self.rubric_id}>"
