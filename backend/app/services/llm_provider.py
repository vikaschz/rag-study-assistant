import asyncio

import httpx


class LLMProviderError(Exception):
    def __init__(self, status_code: int, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class GroqProvider:
    name = "groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    timeout_seconds = 30.0

    def __init__(self, api_key: str, model: str):
        self._api_key = api_key.strip()
        self.model = model.strip()

    async def complete_json(
        self, system_prompt: str, user_content: str, *, reasoning_effort: str | None = None,
        max_completion_tokens: int = 2048, json_schema: dict | None = None,
    ) -> str:
        if not self._api_key or not self.model:
            raise LLMProviderError(503, "Groq is not configured on the server.")

        format_fields = (
            {"response_format": {"type": "json_schema", "json_schema": json_schema}}
            if json_schema is not None else {"response_format": {"type": "json_object"}, "tool_choice": "none"}
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout_seconds, connect=5.0)) as client:
                response = await asyncio.wait_for(
                    client.post(
                        self.endpoint,
                        headers={"Authorization": f"Bearer {self._api_key}"},
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_content},
                            ],
                            **format_fields,
                            "temperature": 0.1,
                            "max_completion_tokens": max_completion_tokens,
                            **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
                        },
                    ),
                    timeout=self.timeout_seconds,
                )
            response.raise_for_status()
        except (httpx.TimeoutException, TimeoutError):
            raise LLMProviderError(504, "Groq timed out. Try again shortly.") from None
        except httpx.HTTPStatusError as error:
            raise self._status_error(error.response) from None
        except httpx.RequestError:
            raise LLMProviderError(503, "Could not reach Groq. Try again shortly.") from None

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
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            return LLMProviderError(
                429, "Groq's rate limit was reached. Try again shortly.",
                retry_after=int(retry_after) if retry_after.isascii() and retry_after.isdecimal()
                and len(retry_after) <= 6 else None,
            )
        return LLMProviderError(502, "Groq could not generate an answer. Try again shortly.")

    @staticmethod
    def _has_model_error(response: httpx.Response) -> bool:
        if response.status_code not in (400, 403):
            return False
        try:
            code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            return False
        return code in ("model_not_found", "model_decommissioned", "model_not_available", "model_permission_blocked")
