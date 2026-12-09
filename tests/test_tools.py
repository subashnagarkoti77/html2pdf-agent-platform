import pytest
from app.tools.base import ToolExecutionContext
from app.tools.implementations.file_tools import FileInfoTool, ListFilesTool, ReadFileTool
from app.tools.registry import ToolRegistry


@pytest.mark.asyncio
async def test_workspace_path_traversal_blocked(test_settings):
    registry = ToolRegistry()
    registry.register(ReadFileTool())
    ctx = ToolExecutionContext(
        conversation_id="c1",
        task_id="t1",
        workspace_dir=str(test_settings.workspace_dir),
        max_file_read_bytes=1024,
    )
    res = await registry.invoke("read_workspace_file", {"path": "../secret.txt"}, ctx)
    assert res.success is False
    assert "escapes the configured workspace" in (res.error or "")


@pytest.mark.asyncio
async def test_file_info_and_read_success(test_settings):
    registry = ToolRegistry()
    registry.register(ListFilesTool())
    registry.register(FileInfoTool())
    registry.register(ReadFileTool())
    ctx = ToolExecutionContext(
        conversation_id="c1",
        task_id="t1",
        workspace_dir=str(test_settings.workspace_dir),
        max_file_read_bytes=1024,
    )

    listed = await registry.invoke("list_workspace_files", {}, ctx)
    assert listed.success is True
    assert listed.data["entries"][0]["name"] == "invoice_1.html"

    info = await registry.invoke("get_file_info", {"path": "invoice_1.html"}, ctx)
    assert info.success is True
    assert info.data["mime_type"] == "text/html"

    read_res = await registry.invoke("read_workspace_file", {"path": "invoice_1.html"}, ctx)
    assert read_res.success is True
    assert read_res.untrusted_data is True
    assert "Invoice 1" in read_res.data["content"]
