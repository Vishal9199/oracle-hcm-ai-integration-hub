"""Model-agnostic AI provider interfaces (zero mandatory paid API keys or vendor SDKs)."""

from abc import ABC, abstractmethod
from typing import Any
import httpx


class ModelProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @abstractmethod
    async def complete(self, prompt: str, *, system: str = "", context: dict[str, Any] | None = None) -> str: ...


class DeterministicProvider(ModelProvider):
    """Offline deterministic provider used for tests, CI, and zero-key enterprise demos."""

    @property
    def provider_name(self) -> str:
        return "deterministic"

    async def complete(self, prompt: str, *, system: str = "", context: dict[str, Any] | None = None) -> str:
        return f"DETERMINISTIC_PLAN:{prompt.strip()}"


class OpenAICompatibleProvider(ModelProvider):
    """Optional OpenAI-compatible HTTP adapter (requires API key & endpoint only at runtime)."""

    def __init__(self, base_url: str, api_key: str, model: str = "gpt-4o-mini") -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    @property
    def provider_name(self) -> str:
        return "openai_compatible"

    async def complete(self, prompt: str, *, system: str = "", context: dict[str, Any] | None = None) -> str:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        *([{"role": "system", "content": system}] if system else []),
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]


class AnthropicCompatibleProvider(ModelProvider):
    """Optional Anthropic-compatible HTTP adapter."""

    def __init__(self, base_url: str, api_key: str, model: str = "claude-3-5-sonnet-latest") -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    @property
    def provider_name(self) -> str:
        return "anthropic_compatible"

    async def complete(self, prompt: str, *, system: str = "", context: dict[str, Any] | None = None) -> str:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/v1/messages",
                headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                json={
                    "model": self.model,
                    "max_tokens": 1024,
                    "system": system,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]


class LocalModelProvider(ModelProvider):
    """Optional local LLM endpoint adapter (e.g. Ollama / vLLM)."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "llama3.1") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    @property
    def provider_name(self) -> str:
        return "local_model"

    async def complete(self, prompt: str, *, system: str = "", context: dict[str, Any] | None = None) -> str:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "prompt": prompt, "system": system, "stream": False},
            )
            resp.raise_for_status()
            return resp.json().get("response", "")
