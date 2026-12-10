"""Tiny email helper.

Sends real email in one of two ways, checked in this order:

1. Brevo HTTPS API - if BREVO_API_KEY is set. Works on hosts that block
   outbound SMTP ports (for example Render's free web services block
   ports 25, 465 and 587). The sender address is MAIL_FROM, or
   MAIL_USERNAME if MAIL_FROM is not set. That sender must be a verified
   sender in the Brevo account.
2. SMTP - if MAIL_SERVER, MAIL_USERNAME and MAIL_PASSWORD are set.

If neither is configured, or sending fails, the email text is printed in
the terminal instead (demo mode), so the project still works with no
internet or mail account.
"""
import json
import os
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage


def _send_via_brevo(to_email, subject, body):
    """Send through Brevo's HTTPS API. Return True only if Brevo accepted it."""
    api_key = os.environ.get("BREVO_API_KEY")
    sender = os.environ.get("MAIL_FROM") or os.environ.get("MAIL_USERNAME")
    if not api_key or not sender:
        return False
    payload = {
        "sender": {"email": sender, "name": "Examination Management Portal"},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": body,
    }
    request = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        print(f"[mail] Brevo API rejected the email: HTTP {exc.code} {detail}")
    except Exception as exc:  # network problem
        print(f"[mail] could not send email via Brevo: {exc}")
    return False


def send_mail(to_email, subject, body):
    """Return True if a real email was sent, False if it was only printed."""
    if _send_via_brevo(to_email, subject, body):
        return True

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
