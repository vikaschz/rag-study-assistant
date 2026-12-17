import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas.auth import (GoogleLoginRequest, LoginRequest, RegistrationChallenge, RegistrationSent,
                              Token, UserCreate, UserRead, VerifyRegistration)
from app.services.auth_limit import limit_login, limit_otp_send, limit_otp_verify, limit_registration
from app.services.google_auth import verify_google_identity
from app.services.registration import begin_registration, finish_registration, resend_code
from app.services.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/register", response_model=RegistrationSent, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(limit_registration), Depends(limit_otp_send)])
def register(payload: UserCreate, db: Session = Depends(get_db)) -> RegistrationSent:
    return begin_registration(db, payload)


@router.post("/register/resend", response_model=RegistrationSent, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(limit_otp_send)])
def resend(payload: RegistrationChallenge, db: Session = Depends(get_db)) -> RegistrationSent:
    return resend_code(db, payload.registration_id)


@router.post("/register/verify", response_model=Token, dependencies=[Depends(limit_otp_verify)])
def verify_registration(payload: VerifyRegistration, db: Session = Depends(get_db)) -> Token:
    user = finish_registration(db, payload)
    return Token(access_token=create_access_token(str(user.id)))


@router.post("/login", response_model=Token, dependencies=[Depends(limit_login)])
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> Token:
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(str(user.id)))


@router.post("/google", response_model=Token, dependencies=[Depends(limit_login)])
def google_login(payload: GoogleLoginRequest, db: Session = Depends(get_db)) -> Token:
    identity = verify_google_identity(payload.credential.get_secret_value())
    by_subject = select(User).where(User.google_sub == identity.sub)
    user = db.scalar(by_subject)
    if user is None:
        email = identity.email.lower()
        conflict = "This email is already registered. Sign in with your original method."
        if db.scalar(select(User.id).where(func.lower(User.email) == email)):
            raise HTTPException(409, conflict)

        base = re.sub(r"[^a-z0-9]+", "_", (identity.name or "").lower()).strip("_") or "learner"
        user = User(
            google_sub=identity.sub,
            email=email,
            username=f"{base[:37]}_{secrets.token_hex(6)}",
            # Keep the non-null password column without assigning a usable password.
            hashed_password=hash_password(secrets.token_urlsafe(48)),
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # Concurrent first sign-ins may have created the same Google account.
            user = db.scalar(by_subject)
            if user is None:
                raise HTTPException(409, conflict) from None
    return Token(access_token=create_access_token(str(user.id)))


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user
