import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, RateLimitError

from app.config import Settings
from app.llm.base import BaseLLMProvider, LLMMessage, LLMResponse, ToolCallRequest
from app.observability.logging import get_logger

logger = get_logger(__name__)


class OpenAICompatibleProvider(BaseLLMProvider):
    """Supports OpenAI, vLLM, NVIDIA NIM, Ollama, and OpenAI-compatible gateways."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=0,  # Managed explicitly for deterministic observability
        )

    def _serialize_messages(self, messages: list[LLMMessage]) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for msg in messages:
            payload: dict[str, Any] = {"role": msg.role}
            if msg.content is not None:
                payload["content"] = msg.content
            if msg.tool_call_id:
                payload["tool_call_id"] = msg.tool_call_id
            if msg.name:
                payload["name"] = msg.name
            if msg.tool_calls:
                payload["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            serialized.append(payload)
        return serialized

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": self._serialize_messages(messages),
            "temperature": temperature if temperature is not None else self.settings.llm_temperature,
            "max_tokens": max_tokens if max_tokens is not None else self.settings.llm_max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        last_exc: Exception | None = None
        for attempt in range(1, self.settings.llm_max_retries + 1):
            try:
                response = await self.client.chat.completions.create(**kwargs)
                choice = response.choices[0]
                message = choice.message

                parsed_calls: list[ToolCallRequest] = []
                if message.tool_calls:
                    for tc in message.tool_calls:
                        try:
                            args = json.loads(tc.function.arguments or "{}")
                        except json.JSONDecodeError:
                            args = {"__raw_invalid_json__": tc.function.arguments}
                        parsed_calls.append(
                            ToolCallRequest(id=tc.id, name=tc.function.name, arguments=args)
                        )

                usage = {}
                if response.usage:
                    usage = {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                    }

                return LLMResponse(
                    content=message.content,
                    tool_calls=parsed_calls,
                    finish_reason=choice.finish_reason or "stop",
                    usage=usage,
                )
            except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
                last_exc = exc
                backoff = min(2 ** (attempt - 1), 8)
                logger.warning(
                    f"Transient LLM error on attempt {attempt}/{self.settings.llm_max_retries}: {type(exc).__name__}. Retrying in {backoff}s."
                )
                if attempt < self.settings.llm_max_retries:
                    await asyncio.sleep(backoff)

        raise RuntimeError(f"LLM provider failed after {self.settings.llm_max_retries} retries: {last_exc}")

    async def stream_generate(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        kwargs: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": self._serialize_messages(messages),
            "temperature": temperature if temperature is not None else self.settings.llm_temperature,
            "max_tokens": max_tokens if max_tokens is not None else self.settings.llm_max_tokens,
            "stream": True,
        }
        stream = await self.client.chat.completions.create(**kwargs)
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
