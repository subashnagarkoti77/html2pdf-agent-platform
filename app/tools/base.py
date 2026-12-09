from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel


class ToolExecutionContext(BaseModel):
    conversation_id: str
    task_id: str
    workspace_dir: str
    max_file_read_bytes: int


class ToolResult(BaseModel):
    success: bool
    data: Any = None
    error: str | None = None
    untrusted_data: bool = False


class BaseTool(ABC):
    name: str
    description: str
    args_schema: type[BaseModel]
    timeout_seconds: float = 15.0
    required_permissions: list[str] = ["workspace:read"]

    def to_openai_schema(self) -> dict[str, Any]:
        schema = self.args_schema.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }

    @abstractmethod
    async def execute(self, args: BaseModel, ctx: ToolExecutionContext) -> ToolResult:
        """Execute the tool with validated Pydantic arguments."""
