import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas.auth import GoogleLoginRequest, LoginRequest, Token, UserCreate, UserRead
from app.services.auth_limit import limit_login, limit_registration
from app.services.google_auth import verify_google_identity
from app.services.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(limit_registration)])
def register(payload: UserCreate, db: Session = Depends(get_db)) -> User:
    existing = db.scalar(
        select(User).where(
            or_(func.lower(User.username) == payload.username, User.email == str(payload.email).lower())
        )
    )
    if existing:
        if existing.username.lower() == payload.username:
            raise HTTPException(status_code=409, detail="Username is already registered")
        raise HTTPException(status_code=409, detail="Email is already registered")

    user = User(username=payload.username, email=str(payload.email).lower(), hashed_password=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email is already registered") from None
    db.refresh(user)
    return user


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
