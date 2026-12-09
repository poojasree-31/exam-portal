from datetime import date, datetime
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from models import Booking, Course, Examination, Slot, StudentProfile, db
from routes import role_required

student_bp = Blueprint("student", __name__, url_prefix="/student")

EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")


def _get_student_profile():
    profile = current_user.student_profile
    if profile is None:
        abort(403)
    return profile


def _sync_slot_status(slot):
    """Update slot status between Available and Full based on remaining seats."""
    # Reload the bookings list so the seat count includes the newest change
    db.session.expire(slot, ["bookings"])
    if slot.status in ("Cancelled", "Completed"):
        return
    if slot.available_seats <= 0:
        slot.status = "Full"
    else:
        slot.status = "Available"


def _can_cancel_booking(booking):
    """Check if a booking can still be cancelled before the booking deadline."""
    if booking.status != "Booked":
        return False
    slot = booking.slot
    exam = slot.examination
    now = datetime.now()
    if exam.status != "Booking Open" or date.today() > exam.booking_end:
        return False
    if datetime.combine(slot.slot_date, slot.start_time) <= now:
        return False
    return True


@student_bp.route("/dashboard")
@role_required("student")
def dashboard():
    profile = _get_student_profile()
    now = datetime.now()

    all_active_exams = (
        Examination.query.join(Course)
        .filter(Course.status == "Active", Examination.status == "Booking Open")
        .order_by(Examination.booking_end.asc())
        .all()
    )
    available_exams = [e for e in all_active_exams if e.is_booking_open()]

    open_exam_ids = [e.id for e in available_exams]
    available_slots = []
    if open_exam_ids:
        candidate_slots = (
            Slot.query.filter(
                Slot.examination_id.in_(open_exam_ids),
                Slot.status == "Available",
            )
            .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
            .all()
        )
        available_slots = [
            s
            for s in candidate_slots
            if s.available_seats > 0
            and datetime.combine(s.slot_date, s.start_time) > now
        ]

    booked_slots = (
        Booking.query.join(Slot)
        .filter(Booking.student_id == profile.id, Booking.status == "Booked")
        .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
        .all()
    )

    upcoming_exams = [
        b
        for b in booked_slots
        if datetime.combine(b.slot.slot_date, b.slot.start_time) >= now
    ]

    all_bookings = (
        Booking.query.join(Slot)
        .filter(Booking.student_id == profile.id)
        .order_by(Slot.slot_date.desc(), Slot.start_time.desc())
        .all()
    )
    published_results = [
        b
        for b in all_bookings
        if b.evaluation is not None and b.slot.examination.results_published
    ]

    booked_exam_ids = {
        b.slot.examination_id
        for b in all_bookings
        if b.status in ("Booked", "Completed")
    }

    cancellable_ids = {b.id for b in booked_slots if _can_cancel_booking(b)}

    return render_template(
        "student/dashboard.html",
        profile=profile,
        available_exams=available_exams,
        available_slots=available_slots,
        upcoming_exams=upcoming_exams,
        booked_slots=booked_slots,
        published_results=published_results,
        booked_exam_ids=booked_exam_ids,
        cancellable_ids=cancellable_ids,
    )


@student_bp.route("/exams")
@role_required("student")
def exams_list():
    profile = _get_student_profile()
    q = request.args.get("q", "").strip()
    course_id = request.args.get("course_id", type=int)
    exam_type = request.args.get("exam_type", "").strip()

    query = Examination.query.join(Course).filter(
        Course.status == "Active", Examination.status != "Draft"
    )
    if q:
        pattern = f"%{q}%"
        query = query.filter(
            db.or_(
                Examination.exam_name.ilike(pattern),
                Course.course_name.ilike(pattern),
                Course.course_code.ilike(pattern),
            )
        )
    if course_id:
        query = query.filter(Examination.course_id == course_id)
    if exam_type in EXAM_TYPES:
        query = query.filter(Examination.exam_type == exam_type)

    exams = query.order_by(Examination.booking_start.asc(), Examination.id.desc()).all()
    courses = Course.query.filter_by(status="Active").order_by(Course.course_code.asc()).all()

    booked_exam_ids = {
        b.slot.examination_id
        for b in Booking.query.join(Slot)
        .filter(
            Booking.student_id == profile.id,
            Booking.status.in_(("Booked", "Completed")),
        )
        .all()
    }

    return render_template(
        "student/exams.html",
        exams=exams,
        courses=courses,
        exam_types=EXAM_TYPES,
        q=q,
        selected_course_id=course_id,
        selected_type=exam_type,
        booked_exam_ids=booked_exam_ids,
    )


@student_bp.route("/exams/<int:exam_id>")
@role_required("student")
def exam_detail(exam_id):
    profile = _get_student_profile()
    exam = db.get_or_404(Examination, exam_id)
    now = datetime.now()

    slots = (
        Slot.query.filter_by(examination_id=exam.id)
        .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
        .all()
    )
    active_booking = (
        Booking.query.join(Slot)
        .filter(
            Booking.student_id == profile.id,
            Slot.examination_id == exam.id,
            Booking.status.in_(("Booked", "Completed")),
        )
        .first()
    )

    return render_template(
        "student/exam_detail.html",
        exam=exam,
        slots=slots,
        active_booking=active_booking,
        now=now,
        datetime_combine=datetime.combine,
    )


@student_bp.route("/slots/<int:slot_id>/book", methods=["POST"])
@role_required("student")
def book_slot(slot_id):
    profile = _get_student_profile()
    slot = db.get_or_404(Slot, slot_id)
    exam = slot.examination
    now = datetime.now()

    # Rule 1: Booking allowed only while status is Booking Open AND today is within booking dates
    if not exam.is_booking_open():
        flash(
            f"Booking is not open for {exam.exam_name} "
            f"(status: {exam.status}, dates: {exam.booking_start} to {exam.booking_end}).",
            "danger",
        )
        return redirect(url_for("student.exam_detail", exam_id=exam.id))

    # Rule 2: Never book a slot whose start date/time is in the past
    if datetime.combine(slot.slot_date, slot.start_time) <= now:
        flash("Cannot book a slot that has already started or passed.", "danger")
        return redirect(url_for("student.exam_detail", exam_id=exam.id))

    # Rule 3: Never exceed capacity / slot must be Available
    if slot.status != "Available" or slot.available_seats <= 0:
        flash("This slot is full or unavailable.", "danger")
        return redirect(url_for("student.exam_detail", exam_id=exam.id))

    # Rule 4: Only one active booking per student per exam
    existing_exam_booking = (
        Booking.query.join(Slot)
        .filter(
            Booking.student_id == profile.id,
            Slot.examination_id == exam.id,
            Booking.status.in_(("Booked", "Completed")),
        )
        .first()
    )
    if existing_exam_booking:
        flash("You already have an active booking for this examination.", "danger")
        return redirect(url_for("student.exam_detail", exam_id=exam.id))

    # Rule 5: No clashing times with another active booking
    clash = (
        Booking.query.join(Slot)
        .filter(
            Booking.student_id == profile.id,
            Booking.status == "Booked",
            Slot.slot_date == slot.slot_date,
            Slot.start_time < slot.end_time,
            Slot.end_time > slot.start_time,
        )
        .first()
    )
    if clash:
        flash(
            f"Time clash with your existing booking for {clash.slot.examination.exam_name} "
            f"on {clash.slot.slot_date} ({clash.slot.start_time.strftime('%H:%M')} - {clash.slot.end_time.strftime('%H:%M')}).",
            "danger",
        )
        return redirect(url_for("student.exam_detail", exam_id=exam.id))

    booking = Booking(student_id=profile.id, slot_id=slot.id, status="Booked")
    db.session.add(booking)
    db.session.flush()
    _sync_slot_status(slot)
    db.session.commit()

    flash("Slot booked successfully.", "success")
    return redirect(url_for("student.bookings_history"))


@student_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("student")
def cancel_booking(booking_id):
    profile = _get_student_profile()
    booking = db.get_or_404(Booking, booking_id)

    if booking.student_id != profile.id:
        abort(403)

    if booking.status != "Booked":
        flash("Only active bookings can be cancelled.", "warning")
        return redirect(url_for("student.bookings_history"))

    if not _can_cancel_booking(booking):
        flash(
            "Cannot cancel after the booking deadline or once the slot has started.",
            "danger",
        )
        return redirect(url_for("student.bookings_history"))

    # Keep the cancelled booking row for complete booking history
    booking.status = "Cancelled"
    db.session.flush()
    _sync_slot_status(booking.slot)
    db.session.commit()

    flash("Booking cancelled. The seat is now available again.", "info")
    return redirect(url_for("student.bookings_history"))


@student_bp.route("/bookings")
@role_required("student")
def bookings_history():
    profile = _get_student_profile()
    bookings = (
        Booking.query.filter_by(student_id=profile.id)
        .order_by(Booking.booking_date.desc(), Booking.id.desc())
        .all()
    )
    cancellable_ids = {b.id for b in bookings if _can_cancel_booking(b)}
    return render_template(
        "student/bookings.html",
        bookings=bookings,
        cancellable_ids=cancellable_ids,
    )


@student_bp.route("/schedule")
@role_required("student")
def exam_schedule():
    profile = _get_student_profile()
    now = datetime.now()
    all_bookings = (
        Booking.query.join(Slot)
        .filter(Booking.student_id == profile.id)
        .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
        .all()
    )

    upcoming = [
        b
        for b in all_bookings
        if b.status == "Booked" and datetime.combine(b.slot.slot_date, b.slot.start_time) >= now
    ]
    past_exams = [
        b
        for b in all_bookings
        if b.status == "Completed"
        or (b.status == "Booked" and datetime.combine(b.slot.slot_date, b.slot.start_time) < now)
        or b.status == "Cancelled"
    ]
    published_results = [
        b
        for b in all_bookings
        if b.evaluation is not None and b.slot.examination.results_published
    ]

    return render_template(
        "student/schedule.html",
        upcoming=upcoming,
        past_exams=past_exams,
        published_results=published_results,
    )


@student_bp.route("/profile", methods=["GET", "POST"])
@role_required("student")
def edit_profile():
    profile = _get_student_profile()

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        roll_number = request.form.get("roll_number", "").strip()
        department = request.form.get("department", "").strip()
        contact = request.form.get("contact", "").strip()

        if not full_name or not roll_number:
            flash("Full name and roll number are required.", "danger")
            return render_template("student/profile.html", profile=profile), 400

        duplicate = StudentProfile.query.filter(
            StudentProfile.roll_number == roll_number,
            StudentProfile.id != profile.id,
        ).first()
        if duplicate:
            flash("Another student already uses this roll number.", "danger")
            return render_template("student/profile.html", profile=profile), 400

        current_user.full_name = full_name
        profile.roll_number = roll_number
        profile.department = department
        profile.contact = contact
        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("student.edit_profile"))

    return render_template("student/profile.html", profile=profile)
