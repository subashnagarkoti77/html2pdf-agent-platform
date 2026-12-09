from typing import Any, Callable, Awaitable
from pydantic import BaseModel, Field
from app.tools.base import BaseTool, ToolExecutionContext, ToolResult


class ManageTaskArgs(BaseModel):
    action: str = Field(..., description="One of: create_subtask, get_status, update_status, list_tasks")
    target_task_id: str | None = Field(default=None, description="Task ID for get_status or update_status")
    title: str | None = Field(default=None, description="Title/description when creating a subtask")
    status: str | None = Field(default=None, description="New status (READY, RUNNING, COMPLETED, FAILED)")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Structured task parameters (e.g. page_size, orientation)")


class TaskManagementTool(BaseTool):
    name = "manage_tasks"
    description = "Create structured subtasks, inspect task status, update progress, or list active tasks in this conversation."
    args_schema = ManageTaskArgs
    timeout_seconds = 10.0
    required_permissions = ["tasks:read", "tasks:write"]

    def __init__(self, task_callback: Callable[[ManageTaskArgs, ToolExecutionContext], Awaitable[dict[str, Any]]]):
        self._callback = task_callback

    async def execute(self, args: ManageTaskArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            result = await self._callback(args, ctx)
            return ToolResult(success=True, data=result)
        except Exception as exc:
            return ToolResult(success=False, error=str(exc))
