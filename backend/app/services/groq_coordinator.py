"""One event-loop-local Groq queue per application lifespan. No prompts or user IDs are stored."""
import asyncio
import json
import re
from collections import deque
from contextlib import asynccontextmanager
from math import ceil

import httpx


def duration(value: str) -> float:
    """Groq reset intervals can contain multiple units, e.g. 2m59.56s."""
    units = {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}
    if not re.fullmatch(r"(?:\d{1,10}(?:\.\d+)?(?:ms|[smhd]))+", value):
        return 0
    return sum(float(n) * units[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|[smhd])", value))


def _number(headers: httpx.Headers, key: str) -> int | None:
    value = headers.get("x-ratelimit-" + key, "")
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 12 else None


def estimate(payload: dict) -> int:
    # Approximate serialized messages AND schemas. Reserve the full output including reasoning.
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
    return ceil(size / 4) + payload["max_completion_tokens"]


class GroqCoordinator:
    def __init__(self, concurrency=1, rpm=10, tpm=8000, progress=lambda label: None):
        self.concurrency = concurrency
        self.rpm = rpm
        self.tpm = tpm
        self._configured_tpm = tpm
        self.progress = progress
        self._queue = deque()
        self._starts = deque()
        self._active = 0
        self._changed = asyncio.Event()
        self._until = 0.0
        self._cooldown_reason = "shared cooldown"
        self._tokens = float(tpm)
        self._updated = None
        self._reset = 0.0
        self._reserved = 0

    def _refresh(self, now):
        while self._starts and self._starts[0] <= now - 60:
            self._starts.popleft()
        if self._reset and now >= self._reset:
            self._tokens = self.tpm - self._reserved
            self._reset = 0
        elif self._updated is not None:
            self._tokens = min(self.tpm - self._reserved, self._tokens + (now - self._updated) * self.tpm / 60)
        self._updated = now

    def _delay(self, now, cost):
        delay = self._until - now
        if len(self._starts) >= self.rpm:
            delay = max(delay, self._starts[0] + 60 - now)
        if cost > self._tokens:
            refill = (cost - self._tokens) * 60 / self.tpm
            if self._reset:
                refill = min(refill, self._reset - now)
            delay = max(delay, refill)
        return max(0, delay)

    @asynccontextmanager
    async def slot(self, payload, deadline):
        # FIFO per HTTP attempt, never per whole summary. Each retry rejoins at the tail.
        loop = asyncio.get_running_loop()
        ticket = object()
        predicted = estimate(payload)
        self._queue.append(ticket)
        try:
            while True:
                now = loop.time()
                self._refresh(now)
                cost = min(predicted, self.tpm)
                head = self._queue[0] is ticket and self._active < self.concurrency
                delay = self._delay(now, cost) if head else 0
                if now >= deadline:
                    raise TimeoutError
                if head and not delay:
                    break
                if delay and not self._active and now + delay >= deadline:
                    reason = self._cooldown_reason if delay == self._until - now else "local request or token limit"
                    raise QuotaWait(ceil(delay), reason)
                self.progress("Waiting for Groq quota. This request will resume automatically."
                              if delay else "Queued for Groq. Waiting for an available slot.")
                self._changed.clear()
                try:
                    async with asyncio.timeout_at(min(deadline, now + delay) if delay else deadline):
                        await self._changed.wait()
                except TimeoutError:
                    if loop.time() >= deadline:
                        raise
        finally:
            self._queue.remove(ticket)
            self._changed.set()
            self.progress(None)

        self._active += 1
        self._starts.append(now)
        self._reserved += cost
        self._tokens -= cost
        try:
            yield cost
        finally:
            self._reserved -= cost
            self._active -= 1
            self._changed.set()

    def observe(self, response: httpx.Response, cost: int, cooldown: float = 0) -> float:
        now = asyncio.get_running_loop().time()
        self._refresh(now)
        headers = response.headers
        reason = "provider retry delay" if "retry-after" in headers else "shared cooldown"
        limit = _number(headers, "limit-tokens")
        if limit:
            self.tpm = min(limit, self._configured_tpm)
        other = self._reserved - cost
        actual = cost if response.is_success else 0
        if response.is_success:
            try:
                usage = response.json()["usage"]
                actual = usage.get("total_tokens")
                if type(actual) is not int or actual < 0:
                    actual = int(usage["prompt_tokens"]) + int(usage["completion_tokens"])
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                actual = cost
        self._tokens = min(self.tpm - other, self._tokens + cost - max(actual, 0))
        remaining = _number(headers, "remaining-tokens")
        if remaining is not None:
            self._tokens = min(self._tokens, remaining - other)
            reset = duration(headers.get("x-ratelimit-reset-tokens", ""))
            self._reset = now + reset if reset else 0
            if remaining == 0 and reset > cooldown:
                cooldown, reason = reset, "token reset"
        # Groq's request headers describe the daily limit, not RPM.
        requests = _number(headers, "remaining-requests")
        # A positive balance may be reserved by another in-flight call. Only a confirmed
        # zero warrants saving a daily cooldown that outlives that call.
        request_reset = duration(headers.get("x-ratelimit-reset-requests", ""))
        if requests == 0 and request_reset > cooldown:
            cooldown, reason = request_reset, "daily request reset"
        if now + cooldown > self._until:
            self._until = now + cooldown
            self._cooldown_reason = reason
        return self._until - now


class QuotaWait(Exception):
    """A known cooldown is longer than this caller's remaining time budget."""

    def __init__(self, seconds: int, reason: str):
        super().__init__(seconds, reason)
        self.seconds = seconds
        self.reason = reason
