# Project Rules — Examination Management Portal (EMP)

Follow these rules in every development step:

1. **Tech Stack Only**: Use Flask, Jinja2, HTML, CSS, and Bootstrap only for the web app. Use SQLite only with Flask-SQLAlchemy for the database, and Flask-Login for authentication and session management.
2. **No JavaScript for Core Features**: Do not use JavaScript to implement any core functionality (routing, validation rules, booking, evaluation, filtering, etc.). HTML5/Bootstrap and Flask routes handle everything.
3. **Programmatic DB & Admin Setup**: The SQLite database, tables, and default Admin user must be created automatically by Python code on app startup — never manually via external tools (such as DB Browser for SQLite).
4. **Viva-Friendly Simple Code**: Keep all code clean, readable, and simple enough for a student to explain in a viva. Add short, helpful comments explaining why/what blocks do.
5. **Server-Side Security & Rules**: Always enforce role permissions, approval checks, date/period checks, and capacity/duplicate rules inside the Flask route handlers (backend), not only by hiding buttons/links in HTML templates.
6. **Incremental Delivery**: Build only what is requested in each step, following the exact step numbers given in the user's prompts. Do not break earlier steps.
7. **Step Wrap-Up Format**: After each step:
   - List the files created or changed.
   - Provide clear instructions on how to test the step locally.
   - Explain the code in simple English with one concrete example.

---

## Folder Structure

```text
exam portal/
├── project_statement.txt     # Original project statement
├── PROJECT_RULES.md          # Project rules, folder structure, and table list
├── requirements.txt          # Python dependencies (Flask, Flask-SQLAlchemy, Flask-Login)
├── config.py                 # App config and SQLite database URI
├── app.py                    # App initialization, DB creation, default Admin seeding
├── models.py                 # SQLAlchemy models (database tables)
├── routes/                   # Flask Blueprints grouped by role
│   ├── __init__.py
│   ├── auth.py               # Login, register, logout
│   ├── admin.py              # Admin dashboard & management routes
│   ├── examiner.py           # Examiner dashboard, slots & evaluations
│   └── student.py            # Student dashboard, bookings, history & results
├── templates/                # Jinja2 + Bootstrap HTML templates
│   ├── base.html
│   ├── auth/
│   ├── admin/
│   ├── examiner/
│   └── student/
├── static/
│   └── css/
│       └── style.css         # Minimal custom CSS on top of Bootstrap
└── instance/
    └── exam_portal.db        # Auto-generated SQLite database
```

---

## Database Tables (SQLite + Flask-SQLAlchemy)

1. **`users`** — Login credentials and role for all accounts (`id`, `email`, `password_hash`, `full_name`, `role` [`admin`/`examiner`/`student`], `is_active`, `created_at`).
2. **`examiner_profiles`** — Faculty details and Admin approval state (`id`, `user_id`, `employee_code`, `department`, `contact_details`, `status` [`pending`/`approved`/`deactivated`]).
3. **`student_profiles`** — Student academic/profile details (`id`, `user_id`, `roll_number`, `department`, `contact_details`).
4. **`courses`** — Courses under which exams run (`id`, `course_code`, `course_name`, `description`, `status`).
5. **`examinations`** — Exams linked to a course with timeline dates and publication flag (`id`, `course_id`, `exam_name`, `exam_type`, `duration_minutes`, `max_marks`, `slot_creation_start`, `slot_creation_end`, `slot_booking_start`, `slot_booking_end`, `status`, `results_published`).
6. **`exam_examiners`** — Assigns examiners to specific examinations (`id`, `examination_id`, `examiner_id`).
7. **`examination_rubrics`** — Evaluation criteria per exam (`id`, `examination_id`, `criterion_name`, `max_marks`, `weightage`, `description`).
8. **`examination_slots`** — Time slots created by an examiner (`id`, `examination_id`, `examiner_id`, `slot_date`, `start_time`, `end_time`, `max_capacity`, `status` [`available`/`full`/`cancelled`/`completed`]). *Note: `available_seats` is not stored; it is calculated as `max_capacity` minus active bookings.*
9. **`bookings`** — Student slot bookings and history (`id`, `student_id`, `slot_id`, `booking_date`, `status` [`booked`/`cancelled`/`completed`]).
10. **`booking_changes`** — Audit log when Admin reschedules a booking or changes the assigned examiner (`id`, `booking_id`, `old_slot_id`, `new_slot_id`, `old_examiner_id`, `new_examiner_id`, `changed_by`, `changed_at`, `reason`).
11. **`evaluations`** — Overall evaluation summary per booking (`id`, `booking_id`, `examiner_id`, `total_marks`, `remarks`, `evaluated_at`). *Note: Result visibility is controlled by `examinations.results_published`.*
12. **`rubric_marks`** — Marks awarded per rubric criterion inside an evaluation (`id`, `evaluation_id`, `rubric_id`, `marks_awarded`).
