"""Ephemeral, per-user progress for the single-worker generation routes."""
import asyncio
from contextvars import ContextVar
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from app.deps import get_current_user
from app.models import User

router = APIRouter(tags=["generation"])
_active: dict[tuple[UUID, UUID], str] = {}
_waiting: dict[tuple[UUID, UUID], dict[asyncio.Task, str]] = {}
_current = ContextVar[tuple[UUID, UUID] | None]("generation", default=None)


async def track_generation(
    x_generation_id: UUID | None = Header(None), user: User = Depends(get_current_user),
):
    if x_generation_id is None:
        yield
        return
    key = (user.id, x_generation_id)
    if key in _active:
        raise HTTPException(409, "This request is already running.")
    token = _current.set(key)
    _active[key] = "Reading source material"
    try:
        yield
    finally:
        _active.pop(key, None)
        _waiting.pop(key, None)
        _current.reset(token)


def waiting(label: str | None) -> None:
    key = _current.get()
    if key in _active:
        tasks = _waiting.setdefault(key, {})
        if label:
            tasks[asyncio.current_task()] = label
        else:
            tasks.pop(asyncio.current_task(), None)


def stage(label: str) -> None:
    key = _current.get()
    if key in _active:
        _active[key] = label


@router.get("/api/generation/{generation_id}")
async def generation_progress(generation_id: UUID, response: Response, user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    key = (user.id, generation_id)
    waits = _waiting.get(key, {}).values()
    return {"stage": next(iter(waits), _active.get(key))}
