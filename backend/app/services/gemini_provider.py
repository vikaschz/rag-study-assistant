from urllib.parse import quote

import httpx

from app.services.llm_provider import LLMHTTPProvider, LLMProviderError, LLMRequestTooLarge, retry_after_seconds


class GeminiProvider(LLMHTTPProvider):
    name = "gemini"

    @property
    def endpoint(self) -> str:
        model = quote(self.model, safe="")
        return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    @property
    def auth_headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._api_key}

    async def complete_json(
        self, system_prompt: str, user_content: str, *, json_schema: dict | None = None,
        max_completion_tokens: int = 4096, reasoning_effort: str | None = None,
        retry: bool = True, deadline: float | None = None,
    ) -> str:
        if not self._api_key or not self.model:
            raise LLMProviderError(503, "Gemini is not configured on the server.")

        response = await self._request({
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_content}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                **({"responseJsonSchema": json_schema["schema"]} if json_schema else {}),
                "maxOutputTokens": max_completion_tokens,
            },
        }, self.max_attempts if retry else 1, deadline)
        try:
            candidate = response["candidates"][0]
            if candidate["finishReason"] == "STOP":
                text = "".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought"))
                if text.strip():
                    return text
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            pass
        raise LLMProviderError(502, "Gemini returned an incomplete response. Try again.")

    @staticmethod
    def _status_error(response: httpx.Response) -> LLMProviderError:
        if response.status_code == 413:
            return LLMRequestTooLarge(502, "Gemini rejected the request size.")
        if response.status_code in (401, 403):
            return LLMProviderError(503, "Gemini denied access. Check the backend key and model access.")
        if response.status_code == 404:
            return LLMProviderError(503, "The configured Gemini model is unavailable. Check GEMINI_MODEL.")
        if response.status_code == 429:
            return LLMProviderError(429, "Gemini's rate limit was reached. Try again shortly.",
                                    retry_after=retry_after_seconds(response))
        return LLMProviderError(502, "Gemini could not generate a response. Try again shortly.",
                                retry_after=retry_after_seconds(response))
