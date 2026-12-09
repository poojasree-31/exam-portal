# Deploying the Examination Management Portal

This is a Flask app (Python), so it needs a Python host — GitHub Pages
cannot run it. The free route below uses GitHub + Render.

## What was prepared for deployment
- `Procfile` and `render.yaml` — tell the host how to start the app
  (`gunicorn app:app`), reading the port from `$PORT`.
- `app.py` — debug mode is now off unless `FLASK_DEBUG=1`; the port
  comes from `$PORT` (hosts assign it).
- `config.py` — `SECRET_KEY`, `DEFAULT_ADMIN_PASSWORD` and
  `DATABASE_URL` can be set from environment variables.
- `models.py` — the SQLite-only `PRAGMA foreign_keys` now runs only on
  SQLite, so the app also works on Postgres.
- `requirements.txt` — added `gunicorn` and `psycopg2-binary`.

## Steps (Render, free)
1. Push this folder to a GitHub repository (files at the repo root).
2. On render.com: New -> Web Service -> connect the GitHub repo.
   Render reads `render.yaml`: build `pip install -r requirements.txt`,
   start `gunicorn app:app ...`, free plan.
3. Wait for the build, then open the `https://<name>.onrender.com` URL.
4. Log in as admin: `admin@emp.local` / `Admin@123`
   (created automatically on first start).

## Important notes
- **Change the admin password** after first login (top menu ->
  Change Password), or set `DEFAULT_ADMIN_PASSWORD` in Render's
  Environment settings *before* the first deploy.
- **Database:** with no `DATABASE_URL` set, the app uses SQLite.
  On Render's free plan the disk is temporary, so data resets when
  the service restarts/redeploys. For data that must survive, add a
  free Postgres database (Render -> New -> PostgreSQL) and set its
  Internal Database URL as `DATABASE_URL` on the web service.
- **Free plan sleep:** the site sleeps after inactivity; the first
  visit after that takes ~30-50 seconds to wake.
- **Email:** forgot-password emails need `MAIL_SERVER`, `MAIL_PORT`,
  `MAIL_USERNAME`, `MAIL_PASSWORD` env vars (Gmail needs an App
  Password). Without them, the reset password is only printed in the
  server log — admin password reset inside the portal still works.
