from datetime import datetime
from flask import Blueprint, flash, redirect, render_template, request, url_for

from flask_login import current_user
from models import (
    BookingChange,
    Booking,
    Course,
    ExamExaminer,
    Examination,
    ExaminerProfile,
    Rubric,
    Slot,
    StudentProfile,
    User,
    db,
)
from routes import role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")
EXAM_STATUSES = ("Draft", "Slot Creation", "Booking Open", "Closed", "Completed")
COURSE_STATUSES = ("Active", "Inactive")


def _parse_date(value):
    """Parse YYYY-MM-DD date input safely, returning None on invalid input."""
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def _validate_exam_dates(sc_start, sc_end, bk_start, bk_end):
    """Ensure all four exam dates are valid and in logical order."""
    if not all([sc_start, sc_end, bk_start, bk_end]):
        return False, "Please provide valid dates for all timeline fields."
    if sc_end < sc_start:
        return False, "Slot creation end date cannot be before slot creation start date."
    if bk_start <= sc_end:
        return False, "Booking start date must be after slot creation end date."
    if bk_end < bk_start:
        return False, "Booking end date cannot be before booking start date."
    return True, None


def _is_weightage_complete(exam):
    """Check whether active rubric weightages for an exam total 100."""
    return abs(exam.active_rubrics_weightage - 100.0) < 0.01


def _extract_exam_form(form):
    """Read and validate common Examination fields from request.form."""
    course_id = form.get("course_id", type=int)
    exam_name = form.get("exam_name", "").strip()
    exam_type = form.get("exam_type", "").strip()
    duration_minutes = form.get("duration_minutes", type=int)
    max_marks = form.get("max_marks", type=int)
    status = form.get("status", "Draft").strip()

    sc_start = _parse_date(form.get("slot_creation_start"))
    sc_end = _parse_date(form.get("slot_creation_end"))
    bk_start = _parse_date(form.get("booking_start"))
    bk_end = _parse_date(form.get("booking_end"))

    course = db.session.get(Course, course_id) if course_id else None
    if not course:
        return None, "Please select a valid course."
    if not exam_name:
        return None, "Examination name is required."
    if exam_type not in EXAM_TYPES:
        return None, "Please select a valid examination type."
    if not duration_minutes or duration_minutes <= 0:
        return None, "Duration must be a positive number of minutes."
    if not max_marks or max_marks <= 0:
        return None, "Maximum marks must be a positive number."
    if status not in EXAM_STATUSES:
        return None, "Please select a valid examination status."

    dates_ok, date_err = _validate_exam_dates(sc_start, sc_end, bk_start, bk_end)
    if not dates_ok:
        return None, date_err

    return {
        "course_id": course.id,
        "exam_name": exam_name,
        "exam_type": exam_type,
        "duration_minutes": duration_minutes,
        "max_marks": max_marks,
        "slot_creation_start": sc_start,
        "slot_creation_end": sc_end,
        "booking_start": bk_start,
        "booking_end": bk_end,
        "status": status,
    }, None


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    stats = {
        "courses": Course.query.count(),
        "examinations": Examination.query.count(),
        "examiners": ExaminerProfile.query.count(),
        "pending_examiners": ExaminerProfile.query.filter_by(status="pending").count(),
        "students": StudentProfile.query.count(),
        "slots": Slot.query.count(),
        "bookings": Booking.query.count(),
    }
    recent_exams = Examination.query.order_by(Examination.id.desc()).limit(5).all()
    return render_template("admin/dashboard.html", stats=stats, recent_exams=recent_exams)


# --- Course Management ---


@admin_bp.route("/courses")
@role_required("admin")
def courses_list():
    courses = Course.query.order_by(Course.course_code.asc()).all()
    return render_template("admin/courses.html", courses=courses)


@admin_bp.route("/courses/<int:course_id>")
@role_required("admin")
def course_detail(course_id):
    course = db.get_or_404(Course, course_id)
    return render_template("admin/course_detail.html", course=course)


@admin_bp.route("/courses/create", methods=["GET", "POST"])
@role_required("admin")
def course_create():
    if request.method == "POST":
        course_code = request.form.get("course_code", "").strip().upper()
        course_name = request.form.get("course_name", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "Active").strip()

        if not course_code or not course_name:
            flash("Course code and course name are required.", "danger")
            return render_template("admin/course_form.html", course=None, statuses=COURSE_STATUSES), 400

        if status not in COURSE_STATUSES:
            flash("Invalid course status.", "danger")
            return render_template("admin/course_form.html", course=None, statuses=COURSE_STATUSES), 400

        if Course.query.filter_by(course_code=course_code).first():
            flash("A course with this code already exists.", "danger")
            return render_template("admin/course_form.html", course=None, statuses=COURSE_STATUSES), 400

        course = Course(
            course_code=course_code,
            course_name=course_name,
            description=description,
            status=status,
        )
        db.session.add(course)
        db.session.commit()
        flash("Course created successfully.", "success")
        return redirect(url_for("admin.courses_list"))

    return render_template("admin/course_form.html", course=None, statuses=COURSE_STATUSES)


@admin_bp.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def course_edit(course_id):
    course = db.get_or_404(Course, course_id)

    if request.method == "POST":
        course_code = request.form.get("course_code", "").strip().upper()
        course_name = request.form.get("course_name", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "Active").strip()

        if not course_code or not course_name:
            flash("Course code and course name are required.", "danger")
            return render_template("admin/course_form.html", course=course, statuses=COURSE_STATUSES), 400

        if status not in COURSE_STATUSES:
            flash("Invalid course status.", "danger")
            return render_template("admin/course_form.html", course=course, statuses=COURSE_STATUSES), 400

        duplicate = Course.query.filter(
            Course.course_code == course_code, Course.id != course.id
        ).first()
        if duplicate:
            flash("Another course already uses this course code.", "danger")
            return render_template("admin/course_form.html", course=course, statuses=COURSE_STATUSES), 400

        course.course_code = course_code
        course.course_name = course_name
        course.description = description
        course.status = status
        db.session.commit()
        flash("Course updated successfully.", "success")
        return redirect(url_for("admin.courses_list"))

    return render_template("admin/course_form.html", course=course, statuses=COURSE_STATUSES)


@admin_bp.route("/courses/<int:course_id>/delete", methods=["POST"])
@role_required("admin")
def course_delete(course_id):
    course = db.get_or_404(Course, course_id)
    if course.has_bookings_or_results:
        course.status = "Inactive"
        db.session.commit()
        flash(
            "Course has existing bookings or results, so it was deactivated instead of deleted to preserve history.",
            "warning",
        )
    else:
        db.session.delete(course)
        db.session.commit()
        flash("Course deleted successfully.", "success")
    return redirect(url_for("admin.courses_list"))


# --- Examination Management ---


@admin_bp.route("/examinations")
@role_required("admin")
def exams_list():
    q = request.args.get("q", "").strip()
    query = Examination.query.join(Course)
    if q:
        like = f"%{q}%"
        conds = [Examination.exam_name.ilike(like), Course.course_name.ilike(like), Course.course_code.ilike(like)]
        if q.isdigit():
            conds.append(Examination.id == int(q))
        query = query.filter(db.or_(*conds))
    exams = query.order_by(Examination.id.desc()).all()
    return render_template("admin/examinations.html", exams=exams, q=q)


@admin_bp.route("/examinations/create", methods=["GET", "POST"])
@role_required("admin")
def exam_create():
    courses = Course.query.filter_by(status="Active").order_by(Course.course_code.asc()).all()

    if request.method == "POST":
        data, err = _extract_exam_form(request.form)
        if err:
            flash(err, "danger")
            return (
                render_template(
                    "admin/exam_form.html",
                    exam=None,
                    courses=courses,
                    exam_types=EXAM_TYPES,
                    exam_statuses=EXAM_STATUSES,
                ),
                400,
            )

        # A brand-new exam has no rubrics yet, so it cannot open immediately
        if data["status"] in ("Slot Creation", "Booking Open", "Completed"):
            flash(
                "Create the examination as Draft first, add rubrics totaling 100%, then open it.",
                "danger",
            )
            return (
                render_template(
                    "admin/exam_form.html",
                    exam=None,
                    courses=courses,
                    exam_types=EXAM_TYPES,
                    exam_statuses=EXAM_STATUSES,
                ),
                400,
            )

        exam = Examination(**data)
        db.session.add(exam)
        db.session.commit()
        flash("Examination created. Now add rubrics totaling 100% and assign examiners.", "success")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    return render_template(
        "admin/exam_form.html",
        exam=None,
        courses=courses,
        exam_types=EXAM_TYPES,
        exam_statuses=EXAM_STATUSES,
    )


@admin_bp.route("/examinations/<int:exam_id>")
@role_required("admin")
def exam_detail(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    assigned_ids = {ea.examiner_id for ea in exam.exam_examiners}
    available_examiners = (
        ExaminerProfile.query.filter_by(status="approved")
        .order_by(ExaminerProfile.name.asc())
        .all()
    )
    unassigned_examiners = [e for e in available_examiners if e.id not in assigned_ids]

    return render_template(
        "admin/exam_detail.html",
        exam=exam,
        unassigned_examiners=unassigned_examiners,
        weightage_ok=_is_weightage_complete(exam),
        evaluated_count=sum(1 for sl in exam.slots for b in sl.bookings if b.evaluation),
    )


@admin_bp.route("/examinations/<int:exam_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def exam_edit(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    courses = Course.query.order_by(Course.course_code.asc()).all()

    if request.method == "POST":
        data, err = _extract_exam_form(request.form)
        if err:
            flash(err, "danger")
            return (
                render_template(
                    "admin/exam_form.html",
                    exam=exam,
                    courses=courses,
                    exam_types=EXAM_TYPES,
                    exam_statuses=EXAM_STATUSES,
                ),
                400,
            )

        if data["status"] in ("Slot Creation", "Booking Open", "Completed") and not _is_weightage_complete(exam):
            flash(
                f"Active rubric weightages total {exam.active_rubrics_weightage}%. They must total 100% before changing status to {data['status']}.",
                "danger",
            )
            return (
                render_template(
                    "admin/exam_form.html",
                    exam=exam,
                    courses=courses,
                    exam_types=EXAM_TYPES,
                    exam_statuses=EXAM_STATUSES,
                ),
                400,
            )

        for key, value in data.items():
            setattr(exam, key, value)
        db.session.commit()
        flash("Examination updated successfully.", "success")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    return render_template(
        "admin/exam_form.html",
        exam=exam,
        courses=courses,
        exam_types=EXAM_TYPES,
        exam_statuses=EXAM_STATUSES,
    )


@admin_bp.route("/examinations/<int:exam_id>/delete", methods=["POST"])
@role_required("admin")
def exam_delete(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    if exam.has_bookings_or_results:
        exam.status = "Closed"
        db.session.commit()
        flash(
            "Examination has existing bookings or results, so it was closed (deactivated) instead of deleted to preserve history.",
            "warning",
        )
    else:
        db.session.delete(exam)
        db.session.commit()
        flash("Examination deleted successfully.", "success")
    return redirect(url_for("admin.exams_list"))


@admin_bp.route("/examinations/<int:exam_id>/assign-examiner", methods=["POST"])
@role_required("admin")
def exam_assign_examiner(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    examiner_id = request.form.get("examiner_id", type=int)

    examiner = db.session.get(ExaminerProfile, examiner_id) if examiner_id else None
    if not examiner or examiner.status != "approved":
        flash("Only approved examiners can be assigned to an examination.", "danger")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    existing = ExamExaminer.query.filter_by(
        examination_id=exam.id, examiner_id=examiner.id
    ).first()
    if existing:
        flash("This examiner is already assigned to this examination.", "warning")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    assignment = ExamExaminer(examination_id=exam.id, examiner_id=examiner.id)
    db.session.add(assignment)
    db.session.commit()
    flash(f"Assigned {examiner.name} to {exam.exam_name}.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


@admin_bp.route(
    "/examinations/<int:exam_id>/remove-examiner/<int:examiner_id>", methods=["POST"]
)
@role_required("admin")
def exam_remove_examiner(exam_id, examiner_id):
    exam = db.get_or_404(Examination, exam_id)
    assignment = ExamExaminer.query.filter_by(
        examination_id=exam.id, examiner_id=examiner_id
    ).first()
    if not assignment:
        flash("Examiner assignment not found.", "warning")
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    has_slots = Slot.query.filter_by(
        examination_id=exam.id, examiner_id=examiner_id
    ).first()
    if has_slots:
        flash(
            "Cannot remove an examiner who already has slots for this examination.",
            "danger",
        )
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    db.session.delete(assignment)
    db.session.commit()
    flash("Examiner removed from examination.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


def _update_exam_phase(exam_id, target_status, required_current=None, require_rubrics=False):
    """Shared helper for opening/closing slot creation and student booking."""
    exam = db.get_or_404(Examination, exam_id)
    if required_current and exam.status != required_current:
        flash(
            f"Cannot change to {target_status} while examination status is {exam.status}.",
            "warning",
        )
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    if require_rubrics and not _is_weightage_complete(exam):
        flash(
            f"Active rubric weightages total {exam.active_rubrics_weightage}%. They must total 100% first.",
            "danger",
        )
        return redirect(url_for("admin.exam_detail", exam_id=exam.id))

    exam.status = target_status
    db.session.commit()
    flash(f"Examination status updated to {target_status}.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


@admin_bp.route("/examinations/<int:exam_id>/open-slot-creation", methods=["POST"])
@role_required("admin")
def exam_open_slot_creation(exam_id):
    return _update_exam_phase(exam_id, "Slot Creation", require_rubrics=True)


@admin_bp.route("/examinations/<int:exam_id>/close-slot-creation", methods=["POST"])
@role_required("admin")
def exam_close_slot_creation(exam_id):
    return _update_exam_phase(exam_id, "Closed", required_current="Slot Creation")


@admin_bp.route("/examinations/<int:exam_id>/open-booking", methods=["POST"])
@role_required("admin")
def exam_open_booking(exam_id):
    return _update_exam_phase(exam_id, "Booking Open", require_rubrics=True)


@admin_bp.route("/examinations/<int:exam_id>/close-booking", methods=["POST"])
@role_required("admin")
def exam_close_booking(exam_id):
    return _update_exam_phase(exam_id, "Closed", required_current="Booking Open")


# --- Examiner Management ---


@admin_bp.route("/examiners")
@role_required("admin")
def examiners_list():
    q = request.args.get("q", "").strip()
    query = ExaminerProfile.query.join(User)
    if q:
        like = f"%{q}%"
        conds = [ExaminerProfile.name.ilike(like), User.email.ilike(like), ExaminerProfile.department.ilike(like)]
        if q.isdigit():
            conds.append(ExaminerProfile.id == int(q))
        query = query.filter(db.or_(*conds))
    examiners = query.order_by(ExaminerProfile.id.desc()).all()
    return render_template("admin/examiners.html", examiners=examiners, q=q)


@admin_bp.route("/examiners/add", methods=["GET", "POST"])
@role_required("admin")
def examiner_add():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        department = request.form.get("department", "").strip()
        contact = request.form.get("contact", "").strip()
        password = request.form.get("password", "")
        status = request.form.get("status", "approved").strip()

        if not full_name or not email or not department or not password:
            flash("Please fill in all required fields.", "danger")
            return render_template("admin/examiner_form.html"), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("admin/examiner_form.html"), 400

        if status not in ("approved", "pending"):
            flash("Invalid initial status.", "danger")
            return render_template("admin/examiner_form.html"), 400

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "danger")
            return render_template("admin/examiner_form.html"), 400

        user = User(
            email=email,
            full_name=full_name,
            role="examiner",
            is_active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        profile = ExaminerProfile(
            user_id=user.id,
            name=full_name,
            department=department,
            contact=contact,
            status=status,
        )
        db.session.add(profile)
        db.session.commit()
        flash(f"Examiner {full_name} added with status '{status}'.", "success")
        return redirect(url_for("admin.examiners_list"))

    return render_template("admin/examiner_form.html")


@admin_bp.route("/examiners/<int:examiner_id>/approve", methods=["POST"])
@role_required("admin")
def examiner_approve(examiner_id):
    profile = db.get_or_404(ExaminerProfile, examiner_id)
    profile.status = "approved"
    profile.user.is_active = True
    db.session.commit()
    flash(f"Examiner {profile.name} has been approved.", "success")
    return redirect(url_for("admin.examiners_list"))


@admin_bp.route("/examiners/<int:examiner_id>/deactivate", methods=["POST"])
@role_required("admin")
def examiner_deactivate(examiner_id):
    profile = db.get_or_404(ExaminerProfile, examiner_id)
    profile.status = "deactivated"
    profile.user.is_active = False
    db.session.commit()
    flash(f"Examiner {profile.name} has been deactivated.", "warning")
    return redirect(url_for("admin.examiners_list"))


# --- Rubric Management ---


@admin_bp.route("/examinations/<int:exam_id>/rubrics")
@role_required("admin")
def rubrics_manage(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    remaining = round(max(0.0, 100.0 - exam.active_rubrics_weightage), 2)
    return render_template(
        "admin/rubrics.html",
        exam=exam,
        remaining_weightage=remaining,
        weightage_ok=_is_weightage_complete(exam),
    )


@admin_bp.route("/examinations/<int:exam_id>/rubrics/add", methods=["POST"])
@role_required("admin")
def rubric_add(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    criterion_name = request.form.get("criterion_name", "").strip()
    max_marks = request.form.get("max_marks", type=int)
    weightage = request.form.get("weightage", type=float)
    description = request.form.get("description", "").strip()

    if not criterion_name:
        flash("Criterion name is required.", "danger")
        return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))

    if not max_marks or max_marks <= 0:
        flash("Criterion max marks must be a positive number.", "danger")
        return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))

    if weightage is None or weightage <= 0 or weightage > 100:
        flash("Weightage must be greater than 0 and at most 100.", "danger")
        return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))

    new_total = round(exam.active_rubrics_weightage + weightage, 2)
    if new_total > 100.0:
        flash(
            f"Adding {weightage}% would make total active weightage {new_total}% (must not exceed 100%).",
            "danger",
        )
        return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))

    rubric = Rubric(
        examination_id=exam.id,
        criterion_name=criterion_name,
        max_marks=max_marks,
        weightage=weightage,
        description=description,
        is_active=True,
    )
    db.session.add(rubric)
    db.session.commit()
    flash("Rubric criterion added.", "success")
    return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))


@admin_bp.route("/rubrics/<int:rubric_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def rubric_edit(rubric_id):
    rubric = db.get_or_404(Rubric, rubric_id)
    exam = rubric.examination

    if request.method == "POST":
        criterion_name = request.form.get("criterion_name", "").strip()
        max_marks = request.form.get("max_marks", type=int)
        weightage = request.form.get("weightage", type=float)
        description = request.form.get("description", "").strip()
        is_active = request.form.get("is_active") == "1"

        if not criterion_name or not max_marks or max_marks <= 0:
            flash("Valid criterion name and positive max marks are required.", "danger")
            return render_template("admin/rubric_edit.html", rubric=rubric, exam=exam), 400

        if weightage is None or weightage <= 0 or weightage > 100:
            flash("Weightage must be greater than 0 and at most 100.", "danger")
            return render_template("admin/rubric_edit.html", rubric=rubric, exam=exam), 400

        other_weightage = sum(
            (r.weightage or 0) for r in exam.active_rubrics if r.id != rubric.id
        )
        new_total = round(other_weightage + (weightage if is_active else 0.0), 2)

        if new_total > 100.0:
            flash(
                f"Total active weightage would become {new_total}% (must not exceed 100%).",
                "danger",
            )
            return render_template("admin/rubric_edit.html", rubric=rubric, exam=exam), 400

        if exam.status in ("Slot Creation", "Booking Open", "Completed") and abs(new_total - 100.0) >= 0.01:
            flash(
                "An open examination must keep active rubric weightages totaling exactly 100%.",
                "danger",
            )
            return render_template("admin/rubric_edit.html", rubric=rubric, exam=exam), 400

        rubric.criterion_name = criterion_name
        rubric.max_marks = max_marks
        rubric.weightage = weightage
        rubric.description = description
        rubric.is_active = is_active
        db.session.commit()
        flash("Rubric criterion updated.", "success")
        return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))

    return render_template("admin/rubric_edit.html", rubric=rubric, exam=exam)


@admin_bp.route("/rubrics/<int:rubric_id>/delete", methods=["POST"])
@role_required("admin")
def rubric_delete(rubric_id):
    rubric = db.get_or_404(Rubric, rubric_id)
    exam = rubric.examination

    if rubric.has_bookings_or_results:
        rubric.is_active = False
        db.session.commit()
        flash(
            "Rubric has existing bookings or results, so it was deactivated instead of deleted to preserve history.",
            "warning",
        )
    else:
        db.session.delete(rubric)
        db.session.commit()
        flash("Rubric criterion deleted.", "success")
    return redirect(url_for("admin.rubrics_manage", exam_id=exam.id))


# --- Oversight: slots, bookings, students, results ---


def _sync_slot_status(slot):
    """Keep slot status in step with free seats."""
    if slot.status in ("Cancelled", "Completed"):
        return
    slot.status = "Full" if slot.available_seats <= 0 else "Available"


@admin_bp.route("/slots")
@role_required("admin")
def slots_list():
    slots = Slot.query.order_by(Slot.slot_date.desc(), Slot.start_time.asc()).all()
    return render_template("admin/slots.html", slots=slots)


@admin_bp.route("/students")
@role_required("admin")
def students_list():
    q = request.args.get("q", "").strip()
    query = StudentProfile.query.join(User)
    if q:
        like = f"%{q}%"
        conds = [User.full_name.ilike(like), StudentProfile.roll_number.ilike(like), User.email.ilike(like)]
        if q.isdigit():
            conds.append(StudentProfile.id == int(q))
        query = query.filter(db.or_(*conds))
    return render_template("admin/students.html", students=query.order_by(StudentProfile.id.desc()).all(), q=q)


@admin_bp.route("/students/<int:student_id>/delete", methods=["GET", "POST"])
@role_required("admin")
def student_delete(student_id):
    profile = db.get_or_404(StudentProfile, student_id)
    if request.method == "GET":
        # Confirmation page first, so removal is never one stray click
            return render_template("admin/student_delete.html", student=profile)
    user = profile.user
    name = user.full_name
    # Remember booked slots so their seats can be freed after deletion
    slots = [booking.slot for booking in profile.bookings]
    # Deleting the user cascades to the profile, bookings,
    # evaluations and booking-change records
    db.session.delete(user)
    db.session.flush()
    for slot in slots:
        _sync_slot_status(slot)
    db.session.commit()
    flash(f"Student {name} has been removed.", "success")
    return redirect(url_for("admin.students_list"))
                          


@admin_bp.route("/bookings")
@role_required("admin")
def bookings_list():
    q = request.args.get("q", "").strip()
    query = Booking.query.join(StudentProfile).join(User).join(Slot).join(Examination)
    if q:
        like = f"%{q}%"
        conds = [User.full_name.ilike(like), StudentProfile.roll_number.ilike(like),
                 Examination.exam_name.ilike(like)]
        if q.isdigit():
            conds.append(Booking.id == int(q))
        query = query.filter(db.or_(*conds))
    return render_template("admin/bookings.html", bookings=query.order_by(Booking.id.desc()).all(), q=q)


@admin_bp.route("/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@role_required("admin")
def booking_reschedule(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.status != "Booked":
        flash("Only active (Booked) bookings can be rescheduled.", "warning")
        return redirect(url_for("admin.bookings_list"))
    old_slot = booking.slot
    # Candidate slots: same exam, other slots that still have seats
    options = [s for s in Slot.query.filter_by(examination_id=old_slot.examination_id).order_by(Slot.slot_date, Slot.start_time).all()
               if s.id != old_slot.id and s.status != "Cancelled" and s.available_seats > 0]

    if request.method == "POST":
        new_slot = db.session.get(Slot, request.form.get("slot_id", type=int) or 0)
        reason = request.form.get("reason", "").strip()
        if new_slot is None or new_slot not in options:
            flash("Choose a valid slot of the same examination that has free seats.", "danger")
            return render_template("admin/reschedule.html", booking=booking, options=options), 400
        clash = (Booking.query.join(Slot).filter(
            Booking.student_id == booking.student_id, Booking.status == "Booked", Booking.id != booking.id,
            Slot.slot_date == new_slot.slot_date, Slot.start_time < new_slot.end_time,
            Slot.end_time > new_slot.start_time).first())
        if clash:
            flash("The student already has another booking at that time.", "danger")
            return render_template("admin/reschedule.html", booking=booking, options=options), 400

        # Log the change first so the old slot and examiner are never lost
        db.session.add(BookingChange(
            booking_id=booking.id, old_slot_id=old_slot.id, new_slot_id=new_slot.id,
            old_examiner_id=old_slot.examiner_id, new_examiner_id=new_slot.examiner_id,
            changed_by=current_user.id, reason=reason or "Rescheduled by Admin"))
        booking.slot_id = new_slot.id
        db.session.flush()
        db.session.refresh(old_slot)
        db.session.refresh(new_slot)
        _sync_slot_status(old_slot)
        _sync_slot_status(new_slot)
        db.session.commit()
        flash("Booking rescheduled.", "success")
        return redirect(url_for("admin.bookings_list"))
    return render_template("admin/reschedule.html", booking=booking, options=options)


@admin_bp.route("/slots/<int:slot_id>/change-examiner", methods=["GET", "POST"])
@role_required("admin")
def slot_change_examiner(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    exam = slot.examination
    # New examiner must be approved and assigned to this exam
    options = [ea.examiner for ea in exam.exam_examiners
               if ea.examiner.status == "approved" and ea.examiner_id != slot.examiner_id]

    if request.method == "POST":
        new = db.session.get(ExaminerProfile, request.form.get("examiner_id", type=int) or 0)
        reason = request.form.get("reason", "").strip()
        if new is None or new not in options:
            flash("Choose an approved examiner assigned to this examination.", "danger")
            return render_template("admin/slot_examiner.html", slot=slot, options=options), 400
        busy = Slot.query.filter(Slot.examiner_id == new.id, Slot.slot_date == slot.slot_date,
                                 Slot.status != "Cancelled", Slot.start_time < slot.end_time,
                                 Slot.end_time > slot.start_time).first()
        if busy:
            flash("That examiner already has a slot at this time.", "danger")
            return render_template("admin/slot_examiner.html", slot=slot, options=options), 400
        old_id = slot.examiner_id
        for b in slot.bookings:
            db.session.add(BookingChange(
                booking_id=b.id, old_slot_id=slot.id, new_slot_id=slot.id,
                old_examiner_id=old_id, new_examiner_id=new.id,
                changed_by=current_user.id, reason=reason or "Examiner changed by Admin"))
        slot.examiner_id = new.id
        db.session.commit()
        flash(f"Examiner changed to {new.name}.", "success")
        return redirect(url_for("admin.slots_list"))
    return render_template("admin/slot_examiner.html", slot=slot, options=options)


@admin_bp.route("/examinations/<int:exam_id>/publish-results", methods=["POST"])
@role_required("admin")
def exam_publish_results(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    publish = request.form.get("publish") == "1"
    exam.results_published = publish
    db.session.commit()
    flash("Results published to students." if publish else "Results hidden from students.", "success")
    return redirect(url_for("admin.exam_detail", exam_id=exam.id))


# --- Password reset (Admin sends a new temporary password to the user's email) ---


@admin_bp.route("/users/<int:user_id>/reset-password", methods=["GET", "POST"])
@role_required("admin")
def reset_password(user_id):
    from routes.auth import email_temp_password

    user = db.get_or_404(User, user_id)
    if user.role not in ("examiner", "student"):
        flash("Only examiner and student passwords can be reset here.", "danger")
        return redirect(url_for("admin.dashboard"))
    back = "admin.examiners_list" if user.role == "examiner" else "admin.students_list"
    if request.method == "POST":
        temp, sent = email_temp_password(user)
        if sent:
            flash(f"A new password was emailed to {user.email}.", "success")
        else:
            flash(
                f"Email is not set up, so it was not sent. Give this temporary password "
                f"to {user.full_name}: {temp}",
                "warning",
            )
        return redirect(url_for(back))
    return render_template("admin/reset_password.html", user=user, back=url_for(back))
