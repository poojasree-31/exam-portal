import os

# Base directory of the project
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _database_uri():
    """Use DATABASE_URL when the host provides one (e.g. Postgres on
    Render/Railway), otherwise fall back to the local SQLite file."""
    url = os.environ.get("DATABASE_URL", "")
    if url:
        # Some hosts still hand out the old postgres:// scheme
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        return url
    return "sqlite:///" + os.path.join(BASE_DIR, "instance", "exam_portal.db")


class Config:
    # Secret key used by Flask and Flask-Login for session cookies.
    # Set SECRET_KEY in the host's environment variables for production.
    SECRET_KEY = os.environ.get("SECRET_KEY", "emp-dev-secret-key")

    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Check connections before use and recycle them regularly, so
    # stale Postgres connections don't cause one-off 500 errors
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    # Default Admin account created automatically on first run.
    # The admin password comes only from the host's env vars
    # (DEFAULT_ADMIN_PASSWORD); there is no built-in fallback password.
    # Setting DEFAULT_ADMIN_EMAIL also updates the existing admin's
    # login email on the next restart.
    DEFAULT_ADMIN_EMAIL = os.environ.get("DEFAULT_ADMIN_EMAIL", "admin@emp.local")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("DEFAULT_ADMIN_PASSWORD")
    DEFAULT_ADMIN_NAME = "System Admin"
