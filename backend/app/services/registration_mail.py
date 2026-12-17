import smtplib
import ssl
from email.message import EmailMessage

from fastapi import HTTPException

from app.config import get_settings


def send_registration_code(email: str, code: str) -> None:
    settings = get_settings()
    password = settings.smtp_password.get_secret_value()
    unavailable = "Could not send a verification email. Please try again later."
    if not all((settings.smtp_host, settings.smtp_username, password, settings.smtp_from_email)):
        raise HTTPException(503, unavailable)

    message = EmailMessage()
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message["Subject"] = "Verify your AskCampus email"
    message.set_content(
        f"Your AskCampus verification code is {code}. It expires in five minutes.\n\n"
        "Enter it only on the registration page you opened. Never share it. "
        "If you didn't request an account, ignore this email."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_username, password)
            smtp.send_message(message)
    except (OSError, ValueError):
        # SMTP errors can contain sensitive server responses.
        raise HTTPException(503, unavailable) from None
