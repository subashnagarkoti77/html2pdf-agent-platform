import asyncio
from typing import Any
from pydantic import ValidationError

from app.observability.logging import get_logger
from app.tools.base import BaseTool, ToolExecutionContext, ToolResult

logger = get_logger(__name__)


class ToolRegistry:
    def __init__(self, allowed_permissions: set[str] | None = None):
        self._tools: dict[str, BaseTool] = {}
        self.allowed_permissions = allowed_permissions or {
            "workspace:read",
            "tasks:read",
            "tasks:write",
            "system:read",
        }

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool registration: {tool.name}")
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name}")

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "timeout_seconds": t.timeout_seconds,
                "permissions": t.required_permissions,
                "parameters": t.args_schema.model_json_schema(),
            }
            for t in self._tools.values()
        ]

    def get_openai_schemas(self) -> list[dict[str, Any]]:
        return [t.to_openai_schema() for t in self._tools.values()]

    async def invoke(
        self, name: str, raw_args: dict[str, Any], ctx: ToolExecutionContext
    ) -> ToolResult:
        tool = self._tools.get(name)
        if not tool:
            return ToolResult(success=False, error=f"Unknown tool '{name}'. Not in allowlist.")

        missing_perms = set(tool.required_permissions) - self.allowed_permissions
        if missing_perms:
            return ToolResult(
                success=False,
                error=f"Permission denied for tool '{name}'. Missing: {sorted(missing_perms)}",
            )

        if "__raw_invalid_json__" in raw_args:
            return ToolResult(
                success=False,
                error=f"Malformed JSON arguments for tool '{name}': {raw_args['__raw_invalid_json__']}",
            )

        try:
            validated_args = tool.args_schema.model_validate(raw_args)
        except ValidationError as exc:
            return ToolResult(
                success=False,
                error=f"Argument validation failed for '{name}': {exc.errors()}",
            )

        try:
            return await asyncio.wait_for(
                tool.execute(validated_args, ctx),
                timeout=tool.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return ToolResult(
                success=False,
                error=f"Tool '{name}' timed out after {tool.timeout_seconds}s.",
            )
        except Exception as exc:
            logger.exception(f"Unhandled error in tool '{name}'")
            return ToolResult(success=False, error=f"Tool execution error: {exc}")
