"""Tiny email helper. Uses SMTP if MAIL_* environment variables are set.

If they are not set, the email text is printed in the terminal instead
(demo mode), so the project still works with no internet or mail account.
"""
import os
import smtplib
from email.message import EmailMessage


def send_mail(to_email, subject, body):
    """Return True if a real email was sent, False if it was only printed."""
    server = os.environ.get("MAIL_SERVER")
    username = os.environ.get("MAIL_USERNAME")
    password = os.environ.get("MAIL_PASSWORD")
    if server and username and password:
        try:
            msg = EmailMessage()
            msg["From"] = username
            msg["To"] = to_email
            msg["Subject"] = subject
            msg.set_content(body)
            with smtplib.SMTP(server, int(os.environ.get("MAIL_PORT", 587)), timeout=15) as s:
                s.starttls()
                s.login(username, password)
                s.send_message(msg)
            return True
        except Exception as exc:  # network / login problem
            print(f"[mail] could not send email: {exc}")
    print("\n" + "=" * 60)
    print(f"[DEMO MAIL - not really sent]  To: {to_email}")
    print(f"Subject: {subject}\n{body}")
    print("=" * 60 + "\n")
    return False
