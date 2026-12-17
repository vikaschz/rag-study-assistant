import asyncio
from contextlib import nullcontext
import random
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import logging
from math import ceil

import httpx

from app.services.groq_coordinator import GroqCoordinator, QuotaWait

logger = logging.getLogger(__name__)
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}


def retry_after_seconds(response: httpx.Response) -> int | None:
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdecimal() and len(value) <= 10:
        return int(value)
    if not value:
        return None
    whole, point, fraction = value.partition(".")
    if point and len(value) <= 16 and whole.isdecimal() and fraction.isdecimal():
        return ceil(float(value))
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


class LLMOutputError(LLMProviderError):
    """The model could not complete the requested output format."""


class LLMRequestTooLarge(LLMProviderError):
    """The provider rejected the size of this individual request."""


class LLMHTTPProvider:
    name: str
    endpoint: str

    coordinator: GroqCoordinator | None = None
    timeout_seconds = 60.0
    completion_budget = 70.0
    max_attempts = 2
    initial_backoff = 0.5

    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient):
        self._api_key = api_key.strip()
        self.model = model.strip()
        self._client = client

    async def complete_json(
        self, system_prompt: str, user_content: str, *, reasoning_effort: str | None = None,
        max_completion_tokens: int = 2048, json_schema: dict | None = None, retry: bool = True,
        deadline: float | None = None,
    ) -> str:
        raise NotImplementedError

    @property
    def auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    async def _request(self, payload: dict, attempts: int, deadline: float | None) -> dict:
        start = asyncio.get_running_loop().time()
        reason = "cancelled"
        tokens = {}
        try:
            response = await self._send(payload, attempts, deadline)
            reason = "invalid_json"
            try:
                body = response.json()
            except ValueError:
                raise LLMProviderError(502, f"{self.name.title()} returned invalid JSON.") from None
            if not isinstance(body, dict):
                raise LLMProviderError(502, f"{self.name.title()} returned invalid JSON.")
            tokens = body.get("usage") or body.get("usageMetadata") or body
            reason = "received"
            return body
        except LLMProviderError as error:
            reason = str(error)
            raise
        finally:
            if not isinstance(tokens, dict):
                tokens = {}
            details = tokens.get("completion_tokens_details")
            if isinstance(details, dict):
                tokens = {**tokens, "reasoning_tokens": details.get("reasoning_tokens")}

            def count(*keys):
                return next((tokens[k] for k in keys if type(tokens.get(k)) is int), None)

            logger.info("provider=%s model=%s latency_ms=%d input_tokens=%s output_tokens=%s reasoning_tokens=%s result=%s",
                        self.name, self.model, (asyncio.get_running_loop().time() - start) * 1000,
                        count("prompt_tokens", "promptTokenCount", "prompt_eval_count"),
                        count("completion_tokens", "candidatesTokenCount", "eval_count"),
                        count("reasoning_tokens", "thoughtsTokenCount"), reason)

    async def _send(self, payload: dict, attempts: int, deadline: float | None) -> httpx.Response:
        loop = asyncio.get_running_loop()
        budget_end = loop.time() + self.completion_budget
        deadline = min(budget_end, deadline) if deadline is not None else budget_end
        coordinated = self.coordinator is not None
        limit = 3 if coordinated and attempts > 1 else attempts
        for attempt in range(1, limit + 1):
            slot = self.coordinator.slot(payload, deadline) if coordinated else nullcontext()
            try:
                async with slot as cost:
                    started = loop.time()
                    async with asyncio.timeout_at(min(deadline, started + self.timeout_seconds)):
                        response = await self._client.post(self.endpoint, headers=self.auth_headers, json=payload)
                    error = None if response.is_success else self._status_error(response)
                    status = response.status_code
                    delay = 0
                    rate_limited = status == 429 and not isinstance(error, LLMRequestTooLarge)
                    if error:
                        backoff = self.initial_backoff * 2 ** (attempt - 1)
                        if coordinated and rate_limited:
                            delay = max(error.retry_after or 0, backoff) + random.uniform(0, backoff / 2)
                        else:
                            delay = error.retry_after if error.retry_after is not None else backoff
                    if coordinated:
                        cooldown = self.coordinator.observe(response, cost, delay if rate_limited else 0)
                        if rate_limited:
                            delay = max(delay, cooldown)
                            if error.retry_after is None or cooldown > error.retry_after + 1:
                                error.retry_after = ceil(delay)
                    retry = (
                        status in TRANSIENT_STATUSES and not isinstance(error, LLMRequestTooLarge)
                        and attempt < (limit if rate_limited else attempts)
                        and loop.time() + delay < deadline
                        and ((coordinated and rate_limited) or
                             (delay <= 2 and (status != 429 or error.retry_after is not None)))
                    )
                    logger.log(logging.WARNING if error else logging.INFO,
                               "provider=%s model=%s status=%d attempt=%d duration_ms=%d retry_delay_s=%.3f retry=%s",
                               self.name, self.model, status, attempt, (loop.time() - started) * 1000, delay, retry)
            except QuotaWait as wait:
                raise LLMProviderError(429, f"Groq rate limit ({wait.reason}). No new request was sent.",
                                       retry_after=wait.seconds) from None
            except (httpx.TimeoutException, TimeoutError):
                logger.warning("%s request timed out on attempt %d", self.name, attempt)
                raise LLMProviderError(504, f"{self.name.title()} timed out. Try again shortly.") from None
            except httpx.RequestError:
                logger.warning("%s transport failed on attempt %d", self.name, attempt)
                raise LLMProviderError(503, f"Could not reach {self.name.title()}. Try again shortly.") from None

            if not error:
                return response
            if not retry:
                raise error
            # The coordinator enforces the entire shared 429 delay on re-entry.
            if not (coordinated and rate_limited):
                await asyncio.sleep(delay)
        raise AssertionError("At least one provider attempt is required")


class GroqProvider(LLMHTTPProvider):
    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient,
                 coordinator: GroqCoordinator | None = None):
        super().__init__(api_key, model, client)
        self.coordinator = coordinator or GroqCoordinator()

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
            choice = response["choices"][0]
            content = choice["message"]["content"]
            if choice["finish_reason"] == "stop" and isinstance(content, str) and content.strip():
                return content
        except (ValueError, KeyError, IndexError, TypeError):
            pass
        logger.warning("provider=groq model=%s invalid or incomplete completion", self.model)
        raise LLMOutputError(502, "Groq returned an incomplete or invalid response.")

    @staticmethod
    def _status_error(response: httpx.Response) -> LLMProviderError:
        if response.status_code == 404 or GroqProvider._has_model_error(response):
            return LLMProviderError(503, "The configured Groq model is unavailable. Check GROQ_MODEL.")
        if response.status_code in (401, 403):
            return LLMProviderError(503, "Groq denied access. Check the server's API key and permissions.")
        delay = retry_after_seconds(response) if response.status_code in TRANSIENT_STATUSES else None
        if response.status_code in (400, 422):
            try:
                error = response.json()["error"]
                code = error.get("code")
                message = str(error.get("message", "")).casefold()
            except (ValueError, KeyError, AttributeError, TypeError):
                code, message = None, ""
            if code == "context_length_exceeded" or any(
                phrase in message for phrase in ("context length", "request too large", "too many tokens")
            ):
                return LLMRequestTooLarge(502, "Groq rejected the request size.")
            if code in ("json_validate_failed", "invalid_json_schema", "failed_generation") or any(
                phrase in message for phrase in ("json", "schema", "response_format", "failed to generate")
            ):
                return LLMOutputError(502, "Groq could not produce the requested structured response.")
            return LLMProviderError(502, f"Groq rejected the generation request (HTTP {response.status_code}).")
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
        return LLMProviderError(502, f"Groq could not generate an answer (HTTP {response.status_code}). "
                                     "Try again shortly.", retry_after=delay)

    @staticmethod
    def _has_model_error(response: httpx.Response) -> bool:
        if response.status_code not in (400, 403):
            return False
        try:
            code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            return False
        return code in ("model_not_found", "model_decommissioned", "model_not_available", "model_permission_blocked")
