import os
from flask import Flask, render_template
from flask_login import LoginManager, current_user
from sqlalchemy import inspect, text

from config import Config
from models import User, db
from routes import redirect_to_dashboard
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.examiner import examiner_bp
from routes.student import student_bp

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    # Flask-Login uses this callback to reload the logged-in user from the session
    return db.session.get(User, int(user_id))


def create_default_admin(app):
    """Create the initial Admin user if none exists yet.

    If an admin already exists and DEFAULT_ADMIN_EMAIL names a
    different, unused email, the admin's login email is updated to it,
    so the admin address can be moved to a real mailbox by env var.
    """
    existing_admin = User.query.filter_by(role="admin").first()
    if existing_admin is not None:
        wanted = (app.config.get("DEFAULT_ADMIN_EMAIL") or "").strip().lower()
        if wanted and existing_admin.email != wanted:
            if User.query.filter_by(email=wanted).first() is None:
                existing_admin.email = wanted
                db.session.commit()
        return
    password = app.config.get("DEFAULT_ADMIN_PASSWORD")
    if not password:
        print("[admin] DEFAULT_ADMIN_PASSWORD is not set; "
              "skipping default admin creation.")
        return
    admin = User(
        email=app.config["DEFAULT_ADMIN_EMAIL"],
        full_name=app.config["DEFAULT_ADMIN_NAME"],
        role="admin",
        is_active=True,
    )
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()


def ensure_schema_columns():
    """Add any new columns to an existing SQLite table without losing data."""
    columns = [
        col["name"] for col in inspect(db.engine).get_columns("examination_rubrics")
    ]
    if "is_active" not in columns:
        db.session.execute(
            text(
                "ALTER TABLE examination_rubrics ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"
            )
        )
        db.session.commit()


def create_app(test_config=None):
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    # Ensure the instance folder exists so SQLite can create exam_portal.db
    os.makedirs(app.instance_path, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)

    # Register role-based route blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(examiner_bp)
    app.register_blueprint(student_bp)

    # Create all tables and seed the default Admin user automatically
    with app.app_context():
        db.create_all()
        ensure_schema_columns()
        create_default_admin(app)

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect_to_dashboard(current_user)
        return render_template("index.html")

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    return app


app = create_app()

if __name__ == "__main__":
    # Local run only; in production gunicorn serves `app:app`.
    # Hosts like Render/Railway pass the port through $PORT.
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
    app.run(host="0.0.0.0", port=port, debug=debug)
