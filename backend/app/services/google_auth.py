from functools import partial
from time import time
from typing import Literal

from fastapi import HTTPException
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from pydantic import BaseModel, EmailStr, Field, StrictBool, StrictInt

from app.config import get_settings


class GoogleIdentity(BaseModel):
    sub: str = Field(min_length=1, max_length=255, pattern=r"^\S+$")
    email: EmailStr = Field(max_length=255)
    email_verified: StrictBool
    name: str | None = None
    picture: str | None = None
    aud: str
    iss: Literal["accounts.google.com", "https://accounts.google.com"]
    exp: StrictInt


def verify_google_identity(credential: str) -> GoogleIdentity:
    client_id = get_settings().google_client_id.strip()
    if not client_id:
        raise HTTPException(503, "Google sign-in is not configured.")

    try:
        transport = partial(Request(), timeout=5)
        claims = id_token.verify_oauth2_token(credential, transport, audience=client_id)
        identity = GoogleIdentity.model_validate(claims)
        if identity.aud != client_id or identity.exp <= time() or not identity.email_verified:
            raise ValueError
    except exceptions.TransportError:
        raise HTTPException(503, "Google sign-in is temporarily unavailable.") from None
    except (ValueError, exceptions.GoogleAuthError):
        raise HTTPException(401, "Invalid or expired Google credential.") from None
    return identity
