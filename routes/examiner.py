from datetime import date, datetime
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, logout_user

from models import Booking, Evaluation, EvaluationScore, ExamExaminer, Examination, Slot, db
from routes import approved_examiner_required, role_required

examiner_bp = Blueprint("examiner", __name__, url_prefix="/examiner")


def _parse_date(value):
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def _parse_time(value):
    try:
        return datetime.strptime(value.strip(), "%H:%M").time()
    except (ValueError, AttributeError):
        return None


def _validate_slot_inputs(profile, exam, slot_date, start_time, end_time, capacity, exclude_slot_id=None):
    """Validate slot date, time order, duration, capacity, and examiner overlap."""
    today = date.today()
    now = datetime.now()
    if not slot_date or not start_time or not end_time:
        return "Please provide a valid date, start time, and end time."
    if slot_date < today:
        return "Slot date cannot be in the past."
    if datetime.combine(slot_date, start_time) <= now:
        return "Slot start time must be in the future."
    if end_time <= start_time:
        return "End time must be after start time."

    slot_minutes = int(
        (datetime.combine(slot_date, end_time) - datetime.combine(slot_date, start_time)).total_seconds() // 60
    )
    if slot_minutes < exam.duration_minutes:
        return (
            f"Slot length ({slot_minutes} min) cannot be shorter than the exam duration "
            f"({exam.duration_minutes} min)."
        )

    if capacity is None or capacity < 1:
        return "Slot capacity must be at least 1."

    # Check if this examiner already has an overlapping non-cancelled slot on the same date
    query = Slot.query.filter(
        Slot.examiner_id == profile.id,
        Slot.slot_date == slot_date,
        Slot.status != "Cancelled",
        Slot.start_time < end_time,
        Slot.end_time > start_time,
    )
    if exclude_slot_id is not None:
        query = query.filter(Slot.id != exclude_slot_id)

    overlap = query.first()
    if overlap:
        return (
            f"Overlaps with your existing slot on {overlap.slot_date} "
            f"({overlap.start_time.strftime('%H:%M')} - {overlap.end_time.strftime('%H:%M')})."
        )
    return None


@examiner_bp.route("/pending")
@role_required("examiner")
def pending():
    profile = current_user.examiner_profile
    if profile is None or profile.status == "deactivated":
        logout_user()
        flash("Your examiner account has been deactivated.", "danger")
        return redirect(url_for("auth.login"))

    if profile.status == "approved":
        return redirect(url_for("examiner.dashboard"))

    return render_template("examiner/pending.html", profile=profile)


@examiner_bp.route("/dashboard")
@approved_examiner_required
def dashboard():
    profile = current_user.examiner_profile
    assigned_exams = (
        Examination.query.join(ExamExaminer)
        .filter(ExamExaminer.examiner_id == profile.id)
        .order_by(Examination.id.desc())
        .all()
    )
    my_slots = (
        Slot.query.filter_by(examiner_id=profile.id)
        .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
        .all()
    )

    students_booked = sum(s.active_bookings_count for s in my_slots)
    pending_evaluations = sum(
        1
        for s in my_slots
        for b in s.bookings
        if b.status == "Booked" and b.evaluation is None
    )

    stats = {
        "assigned_exams": len(assigned_exams),
        "my_slots": len(my_slots),
        "students_booked": students_booked,
        "pending_evaluations": pending_evaluations,
    }
    return render_template(
        "examiner/dashboard.html",
        profile=profile,
        stats=stats,
        assigned_exams=assigned_exams,
        my_slots=my_slots,
    )


@examiner_bp.route("/slots")
@approved_examiner_required
def slots_list():
    profile = current_user.examiner_profile
    my_slots = (
        Slot.query.filter_by(examiner_id=profile.id)
        .order_by(Slot.slot_date.asc(), Slot.start_time.asc())
        .all()
    )
    return render_template("examiner/slots.html", profile=profile, slots=my_slots)


@examiner_bp.route("/slots/create", methods=["GET", "POST"])
@approved_examiner_required
def slot_create():
    profile = current_user.examiner_profile
    assigned_exams = (
        Examination.query.join(ExamExaminer)
        .filter(ExamExaminer.examiner_id == profile.id)
        .order_by(Examination.exam_name.asc())
        .all()
    )
    selected_exam_id = request.args.get("exam_id", type=int)

    if request.method == "POST":
        exam_id = request.form.get("examination_id", type=int)
        slot_date = _parse_date(request.form.get("slot_date"))
        start_time = _parse_time(request.form.get("start_time"))
        end_time = _parse_time(request.form.get("end_time"))
        capacity = request.form.get("capacity", type=int)
        selected_exam_id = exam_id

        # Rule 1: Examiner must be assigned to this exam
        assignment = (
            ExamExaminer.query.filter_by(
                examination_id=exam_id, examiner_id=profile.id
            ).first()
            if exam_id
            else None
        )
        if not assignment:
            flash("You can only create slots for examinations assigned to you.", "danger")
            return (
                render_template(
                    "examiner/slot_form.html",
                    slot=None,
                    assigned_exams=assigned_exams,
                    selected_exam_id=selected_exam_id,
                    today_str=date.today().isoformat(),
                ),
                403,
            )

        exam = assignment.examination
        # Rule 2: Exam status must be Slot Creation AND today must be within slot creation dates
        if not exam.is_slot_creation_open():
            flash(
                f"Slot creation is not open for {exam.exam_name} "
                f"(status: {exam.status}, dates: {exam.slot_creation_start} to {exam.slot_creation_end}).",
                "danger",
            )
            return (
                render_template(
                    "examiner/slot_form.html",
                    slot=None,
                    assigned_exams=assigned_exams,
                    selected_exam_id=selected_exam_id,
                    today_str=date.today().isoformat(),
                ),
                400,
            )

        err = _validate_slot_inputs(profile, exam, slot_date, start_time, end_time, capacity)
        if err:
            flash(err, "danger")
            return (
                render_template(
                    "examiner/slot_form.html",
                    slot=None,
                    assigned_exams=assigned_exams,
                    selected_exam_id=selected_exam_id,
                    today_str=date.today().isoformat(),
                ),
                400,
            )

        slot = Slot(
            examination_id=exam.id,
            examiner_id=profile.id,
            slot_date=slot_date,
            start_time=start_time,
            end_time=end_time,
            capacity=capacity,
            status="Available",
        )
        db.session.add(slot)
        db.session.commit()
        flash("Examination slot created successfully.", "success")
        return redirect(url_for("examiner.slots_list"))

    return render_template(
        "examiner/slot_form.html",
        slot=None,
        assigned_exams=assigned_exams,
        selected_exam_id=selected_exam_id,
        today_str=date.today().isoformat(),
    )


@examiner_bp.route("/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@approved_examiner_required
def slot_edit(slot_id):
    profile = current_user.examiner_profile
    slot = db.get_or_404(Slot, slot_id)

    if slot.examiner_id != profile.id:
        abort(403)

    if not slot.examination.can_modify_slots() or slot.active_bookings_count > 0:
        flash(
            "Slots can only be edited before student booking starts and while no bookings exist.",
            "danger",
        )
        return redirect(url_for("examiner.slots_list"))

    if request.method == "POST":
        slot_date = _parse_date(request.form.get("slot_date"))
        start_time = _parse_time(request.form.get("start_time"))
        end_time = _parse_time(request.form.get("end_time"))
        capacity = request.form.get("capacity", type=int)

        err = _validate_slot_inputs(
            profile, slot.examination, slot_date, start_time, end_time, capacity, exclude_slot_id=slot.id
        )
        if err:
            flash(err, "danger")
            return (
                render_template(
                    "examiner/slot_form.html",
                    slot=slot,
                    assigned_exams=[],
                    selected_exam_id=slot.examination_id,
                    today_str=date.today().isoformat(),
                ),
                400,
            )

        slot.slot_date = slot_date
        slot.start_time = start_time
        slot.end_time = end_time
        slot.capacity = capacity
        db.session.commit()
        flash("Slot updated successfully.", "success")
        return redirect(url_for("examiner.slots_list"))

    return render_template(
        "examiner/slot_form.html",
        slot=slot,
        assigned_exams=[],
        selected_exam_id=slot.examination_id,
        today_str=date.today().isoformat(),
    )


@examiner_bp.route("/slots/<int:slot_id>/delete", methods=["POST"])
@approved_examiner_required
def slot_delete(slot_id):
    profile = current_user.examiner_profile
    slot = db.get_or_404(Slot, slot_id)

    if slot.examiner_id != profile.id:
        abort(403)

    if not slot.examination.can_modify_slots() or slot.active_bookings_count > 0:
        flash(
            "Slots can only be removed before student booking starts and while no bookings exist.",
            "danger",
        )
        return redirect(url_for("examiner.slots_list"))

    db.session.delete(slot)
    db.session.commit()
    flash("Slot removed successfully.", "success")
    return redirect(url_for("examiner.slots_list"))


@examiner_bp.route("/slots/<int:slot_id>/students")
@approved_examiner_required
def slot_students(slot_id):
    profile = current_user.examiner_profile
    slot = db.get_or_404(Slot, slot_id)

    if slot.examiner_id != profile.id:
        abort(403)

    return render_template("examiner/slot_students.html", slot=slot)


@examiner_bp.route("/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@approved_examiner_required
def evaluate(booking_id):
    """Examiner marks a student using the exam rubrics (own slots only)."""
    profile = current_user.examiner_profile
    booking = db.get_or_404(Booking, booking_id)

    # Only the examiner who owns the slot may evaluate its students
    if booking.slot.examiner_id != profile.id:
        abort(403)
    if booking.status == "Cancelled":
        flash("A cancelled booking cannot be evaluated.", "danger")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))

    exam = booking.slot.examination
    rubrics = exam.active_rubrics
    evaluation = booking.evaluation

    # Marks are locked once Admin publishes results
    if exam.results_published:
        flash("Results are already published, so marks can no longer be changed.", "warning")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))

    if request.method == "POST":
        marks = {}
        for r in rubrics:
            value = request.form.get(f"marks_{r.id}", type=float)
            if value is None or value < 0 or value > r.max_marks:
                flash(f"Marks for '{r.criterion_name}' must be between 0 and {r.max_marks}.", "danger")
                return render_template("examiner/evaluate.html", booking=booking, exam=exam,
                                       rubrics=rubrics, evaluation=evaluation), 400
            marks[r.id] = value
        remarks = request.form.get("remarks", "").strip()

        if evaluation is None:
            evaluation = Evaluation(booking_id=booking.id, examiner_id=profile.id)
            db.session.add(evaluation)
            db.session.flush()
        evaluation.remarks = remarks
        evaluation.examiner_id = profile.id
        evaluation.evaluated_at = datetime.utcnow()
        # Replace old rubric marks with the new ones
        for old in list(evaluation.scores):
            db.session.delete(old)
        db.session.flush()
        for rid, value in marks.items():
            db.session.add(EvaluationScore(evaluation_id=evaluation.id, rubric_id=rid, marks_awarded=value))
        # Final score = weighted rubric marks scaled to the exam maximum
        evaluation.total_marks = exam.compute_final_score(marks)
        booking.status = "Completed"
        db.session.commit()
        flash(f"Evaluation saved. Total: {evaluation.total_marks} / {exam.max_marks}.", "success")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))

    return render_template("examiner/evaluate.html", booking=booking, exam=exam,
                           rubrics=rubrics, evaluation=evaluation)
