from app.config import Settings
from app.llm.base import BaseLLMProvider
from app.llm.openai_compatible import OpenAICompatibleProvider


def create_llm_provider(settings: Settings) -> BaseLLMProvider:
    provider = settings.llm_provider.lower()
    if provider in {"openai_compatible", "openai", "vllm", "nvidia_nim"}:
        return OpenAICompatibleProvider(settings)
    # Extension hooks for future native SDK adapters (Anthropic / Google GenAI)
    raise ValueError(f"Unsupported LLM provider configured: {settings.llm_provider}")
