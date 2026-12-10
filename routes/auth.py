from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

import secrets
import string

from mailer import send_mail
from models import ExaminerProfile, StudentProfile, User, db
from routes import redirect_to_dashboard

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html"), 401

        if not user.is_active:
            flash("Your account is inactive. Contact Admin.", "danger")
            return render_template("auth/login.html"), 403

        # Deactivated examiners are never allowed to log in
        if user.role == "examiner":
            profile = user.examiner_profile
            if profile is None or profile.status == "deactivated":
                flash(
                    "Your examiner account has been deactivated. Contact Admin.",
                    "danger",
                )
                return render_template("auth/login.html"), 403

        login_user(user)
        flash("Logged in successfully.", "success")
        return redirect_to_dashboard(user)

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/register")
def register():
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user)
    return render_template("auth/register.html")


@auth_bp.route("/register/student", methods=["GET", "POST"])
def register_student():
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user)

    if request.method == "POST":
        # Role is fixed on the server; admin registration is never allowed
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip()
        department = request.form.get("department", "").strip()
        contact = request.form.get("contact", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not full_name or not email or not roll_number or not password:
            flash("Please fill in all required fields.", "danger")
            return render_template("auth/register_student.html"), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register_student.html"), 400

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register_student.html"), 400

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "danger")
            return render_template("auth/register_student.html"), 400

        if StudentProfile.query.filter_by(roll_number=roll_number).first():
            flash("This roll number is already registered.", "danger")
            return render_template("auth/register_student.html"), 400

        user = User(
            email=email,
            full_name=full_name,
            role="student",
            is_active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        profile = StudentProfile(
            user_id=user.id,
            roll_number=roll_number,
            department=department,
            contact=contact,
        )
        db.session.add(profile)
        db.session.commit()

        flash("Student registration successful. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register_student.html")


@auth_bp.route("/register/examiner", methods=["GET", "POST"])
def register_examiner():
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user)

    if request.method == "POST":
        # Role is fixed on the server; new examiners always start as pending
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        department = request.form.get("department", "").strip()
        contact = request.form.get("contact", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not full_name or not email or not department or not password:
            flash("Please fill in all required fields.", "danger")
            return render_template("auth/register_examiner.html"), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register_examiner.html"), 400

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register_examiner.html"), 400

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "danger")
            return render_template("auth/register_examiner.html"), 400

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
            status="pending",
        )
        db.session.add(profile)
        db.session.commit()

        flash(
            "Examiner registration submitted. You can open your dashboard once Admin approves your account.",
            "info",
        )
        return redirect(url_for("auth.login"))

    return render_template("auth/register_examiner.html")


def make_temp_password(length=10):
    chars = string.ascii_letters + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))


def email_temp_password(user, commit_only_if_sent=False):
    """Email a random temporary password. Returns (password, really_sent).

    With commit_only_if_sent (the public forgot-password flow), the new
    password is only saved when the email really went out, so nobody is
    locked out when mail is not configured. The admin reset flow keeps
    the default: the password is always set, and the admin is shown it
    when the email could not be sent.
    """
    temp = make_temp_password()
    body = (
        f"Hello {user.full_name},\n\n"
        f"Your temporary password for the Examination Management Portal is:\n\n"
        f"    {temp}\n\n"
        "You can log in with it and keep it, or change it any time using "
        "'Change Password' in the top menu.\n"
    )
    sent = send_mail(user.email, "Your Exam Portal password", body)
    if sent or not commit_only_if_sent:
        user.set_password(temp)
        db.session.commit()
        return temp, sent
    return None, False


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is not None:
            # Works for every role, admin included, now that the admin
            # login email is a real mailbox. The password only changes
            # if the email really sent.
            email_temp_password(user, commit_only_if_sent=True)
        # Same message either way so nobody can test which emails exist
        flash("If that email is registered, a new password has been sent to it.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html")


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if not current_user.check_password(current):
            flash("Current password is wrong.", "danger")
        elif len(new) < 6:
            flash("New password must be at least 6 characters.", "danger")
        elif new != confirm:
            flash("New passwords do not match.", "danger")
        else:
            current_user.set_password(new)
            db.session.commit()
            flash("Password changed successfully.", "success")
            return redirect_to_dashboard(current_user)
    return render_template("auth/change_password.html")
