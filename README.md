# Examination Management Portal (EMP)

Flask + Jinja2 + Bootstrap + SQLite (Flask-SQLAlchemy, Flask-Login). No JavaScript is used for any feature.

## Run
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000. The database (`instance/exam_portal.db`) and the admin user are created automatically.

**Admin login:** admin@emp.local / Admin@123

## Roles
- Admin: courses, exams, rubrics, examiners (add/approve/deactivate), timelines, open/close slot creation and booking, view/search everything, reschedule bookings, change slot examiner, publish results.
- Examiner: register, wait for approval, create/edit/remove slots (slot-creation period only), view booked students, evaluate with rubrics.
- Student: register, search exams, book/cancel slots, view history, results and remarks, edit profile.

## Main rules (enforced in the Flask routes)
Slot creation only during the creation period; booking only during the booking period; no overbooking; slot auto-Full / Available again after cancel; one active booking per exam; no clashing times; examiners evaluate only their own slots; booking changes are logged in `booking_changes`.
Score = sum((marks / criterion max) x weightage / 100) x exam max marks.

## Password reset
Admin can reset an examiner's or student's password: Examiners / Students list -> **Reset Password** (min 6 characters, confirmed twice). Students and examiners cannot open this page (403).

## Forgot password / email
- Login page -> **Forgot password?** -> enter email -> a new random password is emailed. The user can keep it or change it with **Change Password** (top menu).
- Admin -> Examiners / Students -> **Reset Password** does the same for a user.
- To send real emails set these before `python app.py` (Gmail needs an App Password):
  `MAIL_SERVER=smtp.gmail.com`, `MAIL_PORT=587`, `MAIL_USERNAME=you@gmail.com`, `MAIL_PASSWORD=app-password`.
  If they are not set, the email text is printed in the terminal (demo mode).
