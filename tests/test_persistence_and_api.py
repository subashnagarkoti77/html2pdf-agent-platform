import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import AgentOrchestrator
from app.api.routes import router
from app.llm.base import LLMResponse
from fastapi import FastAPI
from tests.conftest import MockScriptedLLM


@pytest.mark.asyncio
async def test_multi_turn_api_flow(test_settings, db_manager):
    llm = MockScriptedLLM(
        [
            LLMResponse(content="What page size and orientation would you like for sample_invoice.html?"),
            LLMResponse(content="Understood: A4 Landscape. Subtask recorded."),
        ]
    )
    orch = AgentOrchestrator(settings=test_settings, db=db_manager, llm=llm)
    await orch.startup()

    test_app = FastAPI()
    test_app.include_router(router)
    test_app.state.orchestrator = orch

    headers = {"Authorization": "Bearer test-token"}
    with TestClient(test_app) as client:
        # 1. Create conversation
        c_res = client.post("/api/conversations", json={"title": "Invoice Job"}, headers=headers)
        assert c_res.status_code == 201
        conv_id = c_res.json()["id"]

        # 2. First turn
        m1 = client.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "Convert sample_invoice.html to PDF"},
            headers=headers,
        )
        assert m1.status_code == 200
        assert "page size" in m1.json()["reply"].lower()

        # 3. Second turn
        m2 = client.post(
            f"/api/conversations/{conv_id}/messages",
            json={"content": "A4 Landscape"},
            headers=headers,
        )
        assert m2.status_code == 200
        task_id = m2.json()["task_id"]

        # 4. Verify task status endpoint
        t_res = client.get(f"/api/tasks/{task_id}", headers=headers)
        assert t_res.status_code == 200
        assert t_res.json()["status"] == "COMPLETED"

        # 5. Verify tools listing endpoint
        tools_res = client.get("/api/tools", headers=headers)
        assert tools_res.status_code == 200
        tool_names = [t["name"] for t in tools_res.json()["tools"]]
        assert "read_workspace_file" in tool_names
