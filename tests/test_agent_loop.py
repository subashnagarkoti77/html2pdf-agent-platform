import pytest
from app.agent.orchestrator import AgentOrchestrator
from app.agent.state import TaskStatus
from app.llm.base import LLMResponse, ToolCallRequest
from app.persistence.repositories import PersistenceRepository
from tests.conftest import MockScriptedLLM


@pytest.mark.asyncio
async def test_tool_calling_and_untrusted_wrapping(test_settings, db_manager):
    llm = MockScriptedLLM(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="call_1",
                        name="read_workspace_file",
                        arguments={"path": "invoice_1.html"},
                    )
                ]
            ),
            LLMResponse(content="Verified invoice_1.html (35 bytes). Ready for A4 conversion."),
        ]
    )
    orch = AgentOrchestrator(settings=test_settings, db=db_manager, llm=llm)
    await orch.startup()

    async with db_manager.session_factory() as session:
        conv = await PersistenceRepository(session).create_conversation("Test")

    res = await orch.process_user_message(conv.id, "Check invoice_1.html")
    assert res["task_status"] == TaskStatus.COMPLETED.value
    assert "Verified invoice_1.html" in res["reply"]

    # Verify untrusted data tag was sent to the LLM on iteration 2
    second_call_messages = llm.received_calls[1]
    tool_msgs = [m for m in second_call_messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "<untrusted_tool_output>" in (tool_msgs[0].content or "")


@pytest.mark.asyncio
async def test_max_iteration_guardrail(test_settings, db_manager):
    infinite_calls = [
        LLMResponse(tool_calls=[ToolCallRequest(id=f"c_{i}", name="list_workspace_files", arguments={})])
        for i in range(10)
    ]
    llm = MockScriptedLLM(infinite_calls)
    orch = AgentOrchestrator(settings=test_settings, db=db_manager, llm=llm)
    await orch.startup()

    async with db_manager.session_factory() as session:
        conv = await PersistenceRepository(session).create_conversation("Loop Test")

    res = await orch.process_user_message(conv.id, "List files forever")
    assert res["task_status"] == TaskStatus.FAILED.value
    assert "maximum iteration limit" in res["reply"]


@pytest.mark.asyncio
async def test_restart_recovery(test_settings, db_manager):
    async with db_manager.session_factory() as session:
        repo = PersistenceRepository(session)
        conv = await repo.create_conversation("Crash Test")
        task = await repo.create_task(conv.id, "Interrupted job")
        await repo.update_task(task.id, status=TaskStatus.RUNNING)

    # Simulate application restart
    orch = AgentOrchestrator(settings=test_settings, db=db_manager, llm=MockScriptedLLM([]))
    await orch.startup()

    async with db_manager.session_factory() as session:
        recovered = await PersistenceRepository(session).get_task(task.id)
        assert recovered is not None
        assert recovered.status == TaskStatus.FAILED.value
        assert "Interrupted by application restart" in (recovered.failure_reason or "")
