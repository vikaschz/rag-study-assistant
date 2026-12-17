import hmac
import secrets
import uuid
from math import ceil
from time import time

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PendingRegistration, User
from app.schemas.auth import RegistrationSent, UserCreate, VerifyRegistration
from app.services.registration_mail import send_registration_code
from app.services.security import hash_password

LIFETIME = 300
COOLDOWN = 60
MAX_ATTEMPTS = 5
CONFLICT = "Unable to register with these details. Try signing in or use different details."
EXPIRED = "Registration expired or unavailable. Please register again."


def otp_digest(registration_id: uuid.UUID, otp: str) -> str:
    # Bind the low-entropy code to this challenge and a server-side secret.
    key = get_settings().jwt_secret_key.encode()
    return hmac.digest(key, f"registration-otp:{registration_id}:{otp}".encode(), "sha256").hex()


def cleanup(db: Session) -> None:
    db.execute(delete(PendingRegistration).where(PendingRegistration.expires_at <= time()))
    db.commit()


def get_pending(db: Session, registration_id: uuid.UUID) -> PendingRegistration:
    cleanup(db)
    pending = db.get(PendingRegistration, registration_id, with_for_update=True)
    if not pending or pending.expires_at <= time():
        raise HTTPException(410, EXPIRED)
    return pending


def check_cooldown(pending: PendingRegistration) -> None:
    remaining = ceil(pending.resend_at - time())
    if remaining > 0:
        raise HTTPException(429, "Please wait before requesting another code.",
                            headers={"Retry-After": str(remaining)})


def issue_code(db: Session, pending: PendingRegistration) -> RegistrationSent:
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        digest = otp_digest(pending.id, code)
        if digest != pending.otp_hash:
            break
    pending.otp_hash = digest
    pending.attempts = 0
    # Placeholders exist only in the uncommitted reservation. Start both
    # timers after SMTP accepts the message.
    pending.expires_at = pending.resend_at = 0
    try:
        # Reserve the unique email before SMTP. A delivery failure rolls back
        # the entire transaction, including any previously valid code.
        db.flush()
        send_registration_code(pending.email, code)
        now = time()
        pending.expires_at = now + LIFETIME
        pending.resend_at = now + COOLDOWN
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, CONFLICT) from None
    return RegistrationSent(registration_id=pending.id, expires_in=LIFETIME, resend_in=COOLDOWN)


def begin_registration(db: Session, payload: UserCreate) -> RegistrationSent:
    cleanup(db)
    email = payload.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, CONFLICT)
    username = payload.name or payload.username
    if db.scalar(select(User.id).where(func.lower(User.username) == username.lower())):
        if payload.username:
            raise HTTPException(409, CONFLICT)
        username = f"{username[:41]}_{secrets.token_hex(4)}"

    pending = db.scalar(select(PendingRegistration).where(PendingRegistration.email == email).with_for_update())
    if pending:
        check_cooldown(pending)
    else:
        pending = PendingRegistration(email=email)
        db.add(pending)
    # A fresh signup must never verify a password chosen in a different browser.
    pending.id = uuid.uuid4()
    pending.username = username
    pending.hashed_password = hash_password(payload.password.get_secret_value())
    return issue_code(db, pending)


def resend_code(db: Session, registration_id: uuid.UUID) -> RegistrationSent:
    pending = get_pending(db, registration_id)
    check_cooldown(pending)
    if db.scalar(select(User.id).where(User.email == pending.email)):
        db.delete(pending)
        db.commit()
        raise HTTPException(410, EXPIRED)
    return issue_code(db, pending)


def finish_registration(db: Session, payload: VerifyRegistration) -> User:
    pending = get_pending(db, payload.registration_id)
    locked = "Too many incorrect codes. Request a new code."
    if pending.attempts >= MAX_ATTEMPTS:
        raise HTTPException(429, locked)
    if not hmac.compare_digest(pending.otp_hash, otp_digest(pending.id, payload.otp)):
        pending.attempts += 1
        db.commit()
        if pending.attempts >= MAX_ATTEMPTS:
            raise HTTPException(429, locked)
        raise HTTPException(400, "Incorrect code. Try again.")

    user = User(username=pending.username, email=pending.email, hashed_password=pending.hashed_password)
    db.add(user)
    db.delete(pending)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, CONFLICT) from None
    return user
