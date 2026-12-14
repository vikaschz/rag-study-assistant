import asyncio
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import logging
from math import ceil

import httpx

logger = logging.getLogger(__name__)
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}


def retry_after_seconds(response: httpx.Response) -> int | None:
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdecimal() and len(value) <= 10:
        return int(value)
    if not value:
        return None
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0, ceil((when - datetime.now(UTC)).total_seconds()))
    except (ValueError, OverflowError):
        return None


class LLMProviderError(Exception):
    def __init__(self, status_code: int, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after

    @property
    def headers(self) -> dict[str, str] | None:
        return {"Retry-After": str(self.retry_after)} if self.retry_after is not None else None


class LLMRequestTooLarge(LLMProviderError):
    """The provider rejected the size of this individual request."""


class LLMHTTPProvider:
    name: str
    endpoint: str

    timeout_seconds = 60.0
    completion_budget = 70.0
    max_attempts = 3
    initial_backoff = 0.5

    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient):
        self._api_key = api_key.strip()
        self.model = model.strip()
        self._client = client

    @property
    def auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    async def _request(self, payload: dict, attempts: int, deadline: float | None) -> httpx.Response:
        loop = asyncio.get_running_loop()
        budget_end = loop.time() + self.completion_budget
        deadline = min(budget_end, deadline) if deadline is not None else budget_end
        for attempt in range(1, attempts + 1):
            try:
                if loop.time() >= deadline:
                    raise TimeoutError
                async with asyncio.timeout_at(min(deadline, loop.time() + self.timeout_seconds)):
                    response = await self._client.post(
                        self.endpoint, headers=self.auth_headers, json=payload,
                    )
            except (httpx.TimeoutException, TimeoutError):
                logger.warning("%s request timed out on attempt %d", self.name, attempt)
                raise LLMProviderError(504, f"{self.name.title()} timed out. Try again shortly.") from None
            except httpx.RequestError:
                logger.warning("%s transport failed on attempt %d", self.name, attempt)
                raise LLMProviderError(503, f"Could not reach {self.name.title()}. Try again shortly.") from None

            if response.is_success:
                return response
            error = self._status_error(response)
            delay = error.retry_after if error.retry_after is not None else self.initial_backoff * 2 ** (attempt - 1)
            will_retry = (
                not isinstance(error, LLMRequestTooLarge) and response.status_code in TRANSIENT_STATUSES
                and attempt < attempts and loop.time() + delay < deadline
            )
            logger.warning("%s HTTP %d on attempt %d/%d. Retry delay: %s",
                           self.name, response.status_code, attempt, attempts, delay if will_retry else "none")
            if not will_retry:
                raise error
            await asyncio.sleep(delay)
        raise AssertionError("At least one Groq attempt is required")

class GroqProvider(LLMHTTPProvider):
    name = "groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    async def complete_json(
        self, system_prompt: str, user_content: str, *, reasoning_effort: str | None = None,
        max_completion_tokens: int = 2048, json_schema: dict | None = None, retry: bool = True,
        deadline: float | None = None,
    ) -> str:
        if not self._api_key or not self.model:
            raise LLMProviderError(503, "Groq is not configured on the server.")

        format_fields = (
            {"response_format": {"type": "json_schema", "json_schema": json_schema}}
            if json_schema is not None else {"response_format": {"type": "json_object"}, "tool_choice": "none"}
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            **format_fields, "temperature": 0.1, "max_completion_tokens": max_completion_tokens,
            **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
        }
        response = await self._request(payload, self.max_attempts if retry else 1, deadline)
        try:
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice["finish_reason"] == "stop" and isinstance(content, str) and content.strip():
                return content
        except (ValueError, KeyError, IndexError, TypeError):
            pass
        raise LLMProviderError(502, "Groq returned an incomplete or invalid response.")

    @staticmethod
    def _status_error(response: httpx.Response) -> LLMProviderError:
        if response.status_code == 404 or GroqProvider._has_model_error(response):
            return LLMProviderError(503, "The configured Groq model is unavailable. Check GROQ_MODEL.")
        if response.status_code in (401, 403):
            return LLMProviderError(503, "Groq denied access. Check the server's API key and permissions.")
        delay = retry_after_seconds(response) if response.status_code in TRANSIENT_STATUSES else None
        if response.status_code == 413:
            return LLMRequestTooLarge(502, "Groq rejected the request size.")
        if response.status_code == 429:
            try:
                message = response.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                message = ""
            if isinstance(message, str) and "request too large" in message.casefold():
                return LLMRequestTooLarge(429, "Groq's per-request token budget was exceeded.", retry_after=delay)
            return LLMProviderError(429, "Groq's rate limit was reached. Try again shortly.", retry_after=delay)
        return LLMProviderError(502, "Groq could not generate an answer. Try again shortly.", retry_after=delay)

    @staticmethod
    def _has_model_error(response: httpx.Response) -> bool:
        if response.status_code not in (400, 403):
            return False
        try:
            code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            return False
        return code in ("model_not_found", "model_decommissioned", "model_not_available", "model_permission_blocked")
