import uuid

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import GenerationTask, get_settings
from app.database import get_db
from app.models import User
from app.services.llm_provider import GroqProvider
from app.services.gemini_provider import GeminiProvider
from app.services.ollama_provider import OllamaProvider
from app.services.security import decode_access_token

Provider = GroqProvider | GeminiProvider | OllamaProvider

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def provider_for(task: GenerationTask):
    async def dependency(request: Request) -> Provider:
        return select_provider(request, task)

    return dependency


def select_provider(request: Request, task: GenerationTask) -> Provider:
    name, model, key = get_settings().generation_config(task)
    client = request.state.groq_client
    if name == "gemini":
        return GeminiProvider(key.get_secret_value(), model, client)
    if name == "ollama":
        return OllamaProvider("", model, client)
    return GroqProvider(key.get_secret_value(), model, client, request.state.groq_coordinator)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload.get("sub"))
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise credentials_error from None
    user = db.get(User, user_id)
    if user is None:
        raise credentials_error
    return user
