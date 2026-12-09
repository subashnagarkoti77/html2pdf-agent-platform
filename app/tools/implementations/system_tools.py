import platform
from pydantic import BaseModel
from app.config import Settings
from app.tools.base import BaseTool, ToolExecutionContext, ToolResult


class SystemInfoArgs(BaseModel):
    pass


class SystemInfoTool(BaseTool):
    name = "get_system_info"
    description = "Retrieve permitted runtime metadata, application version, current task ID, and registered capabilities."
    args_schema = SystemInfoArgs
    timeout_seconds = 5.0
    required_permissions = ["system:read"]

    def __init__(self, settings: Settings, list_tools_fn):
        self._settings = settings
        self._list_tools_fn = list_tools_fn

    async def execute(self, args: SystemInfoArgs, ctx: ToolExecutionContext) -> ToolResult:
        return ToolResult(
            success=True,
            data={
                "app_name": self._settings.app_name,
                "app_version": self._settings.app_version,
                "environment": self._settings.environment,
                "python_version": platform.python_version(),
                "current_conversation_id": ctx.conversation_id,
                "current_task_id": ctx.task_id,
                "pdf_engine_status": "not_provisioned_milestone_1",
                "available_tools": [t["name"] for t in self._list_tools_fn()],
            },
        )
