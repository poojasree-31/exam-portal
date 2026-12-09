from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user, login_required, logout_user


def redirect_to_dashboard(user):
    """Send a logged-in user to the home page for their role."""
    if user.role == "admin":
        return redirect(url_for("admin.dashboard"))
    if user.role == "examiner":
        profile = user.examiner_profile
        if profile and profile.status == "approved":
            return redirect(url_for("examiner.dashboard"))
        return redirect(url_for("examiner.pending"))
    if user.role == "student":
        return redirect(url_for("student.dashboard"))
    return redirect(url_for("index"))


def role_required(*roles):
    """Allow access only if the logged-in user has one of the given roles."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.is_active:
                logout_user()
                flash("Your account is inactive.", "danger")
                return redirect(url_for("auth.login"))

            if current_user.role not in roles:
                # Server-side block even if the user types the URL directly
                abort(403)

            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def approved_examiner_required(view_func):
    """Allow access only to Examiners whose profile is approved by Admin."""

    @wraps(view_func)
    @role_required("examiner")
    def wrapped(*args, **kwargs):
        profile = current_user.examiner_profile
        if profile is None or profile.status == "deactivated":
            logout_user()
            flash("Your examiner account has been deactivated.", "danger")
            return redirect(url_for("auth.login"))

        if profile.status != "approved":
            flash("Your examiner account is pending Admin approval.", "warning")
            return redirect(url_for("examiner.pending"))

        return view_func(*args, **kwargs)

    return wrapped
