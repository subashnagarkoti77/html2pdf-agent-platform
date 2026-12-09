from collections.abc import AsyncIterator
import pytest
from app.config import Settings
from app.llm.base import BaseLLMProvider, LLMMessage, LLMResponse
from app.persistence.database import DatabaseManager


class MockScriptedLLM(BaseLLMProvider):
    """Deterministic LLM mock returning scripted responses in sequence."""

    def __init__(self, responses: list[LLMResponse | Exception]):
        self._responses = list(responses)
        self.received_calls: list[list[LLMMessage]] = []

    async def generate(self, messages, tools=None, temperature=None, max_tokens=None) -> LLMResponse:
        self.received_calls.append(messages)
        if not self._responses:
            return LLMResponse(content="Default fallback response.")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    async def stream_generate(self, messages, tools=None, temperature=None, max_tokens=None) -> AsyncIterator[str]:
        yield "streamed"


@pytest.fixture
def test_settings(tmp_path) -> Settings:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "invoice_1.html").write_text("<html><body>Invoice 1</body></html>", encoding="utf-8")
    return Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        workspace_dir=ws,
        max_agent_iterations=4,
        api_bearer_token="test-token",
    )


@pytest.fixture
async def db_manager(test_settings: Settings):
    db = DatabaseManager(test_settings.database_url)
    await db.init_models()
    yield db
    await db.dispose()
