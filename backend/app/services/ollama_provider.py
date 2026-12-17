import httpx

from app.services.llm_provider import LLMHTTPProvider, LLMProviderError, retry_after_seconds


class OllamaProvider(LLMHTTPProvider):
    name = "ollama"
    endpoint = "http://127.0.0.1:11434/api/chat"

    @property
    def auth_headers(self) -> dict[str, str]:
        return {}

    async def complete_json(
        self, system_prompt: str, user_content: str, *, json_schema: dict | None = None,
        max_completion_tokens: int = 2048, reasoning_effort: str | None = None,
        retry: bool = True, deadline: float | None = None,
    ) -> str:
        if not self.model:
            raise LLMProviderError(503, "Set OLLAMA_MODEL to an installed local model.")
        body = await self._request({
            "model": self.model, "stream": False,
            "format": json_schema["schema"] if json_schema else "json",
            "messages": [{"role": "system", "content": system_prompt},
                         {"role": "user", "content": user_content}],
            "options": {"temperature": 0.1, "num_predict": max_completion_tokens},
        }, self.max_attempts if retry else 1, deadline)
        message = body.get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if body.get("done") and body.get("done_reason") != "length" and isinstance(text, str) and text.strip():
            return text
        raise LLMProviderError(502, "Ollama returned an incomplete response.")

    @staticmethod
    def _status_error(response: httpx.Response) -> LLMProviderError:
        if response.status_code == 404:
            return LLMProviderError(503, "Check the installed Ollama model.")
        return LLMProviderError(429 if response.status_code == 429 else 502,
                                "Ollama could not generate a response.", retry_after=retry_after_seconds(response))
