import asyncio
from typing import Any

from app.agent.execution_loop import AgentExecutionLoop
from app.agent.state import TaskStatus
from app.config import Settings
from app.conversation.context import ContextWindowManager
from app.llm.base import BaseLLMProvider
from app.observability.logging import get_logger
from app.persistence.database import DatabaseManager
from app.persistence.repositories import PersistenceRepository
from app.tools.base import ToolExecutionContext
from app.tools.implementations.file_tools import FileInfoTool, ListFilesTool, ReadFileTool
from app.tools.implementations.pdf_tools import (
    RenderPdfSandboxTool,
    ValidateHtmlTool,
    ValidatePdfArtifactTool,
)
from app.tools.implementations.system_tools import SystemInfoTool
from app.tools.implementations.task_tools import ManageTaskArgs, TaskManagementTool
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


class AgentOrchestrator:
    def __init__(self, settings: Settings, db: DatabaseManager, llm: BaseLLMProvider):
        self.settings = settings
        self.db = db
        self.llm = llm
        self.context_manager = ContextWindowManager(max_messages=settings.max_context_messages)
        self.tool_registry = ToolRegistry(
            allowed_permissions={
                "workspace:read",
                "tasks:read",
                "tasks:write",
                "system:read",
                "sandbox:execute",
                "artifacts:read",
            }
        )
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._register_default_tools()

        self.loop = AgentExecutionLoop(
            settings=settings,
            llm=llm,
            tool_registry=self.tool_registry,
            context_manager=self.context_manager,
        )

    def _register_default_tools(self) -> None:
        self.tool_registry.register(FileInfoTool())
        self.tool_registry.register(ListFilesTool())
        self.tool_registry.register(ReadFileTool())
        self.tool_registry.register(TaskManagementTool(self._handle_task_tool))
        self.tool_registry.register(SystemInfoTool(self.settings, self.tool_registry.list_tools))
        self.tool_registry.register(ValidateHtmlTool())
        self.tool_registry.register(RenderPdfSandboxTool(self.settings))
        self.tool_registry.register(ValidatePdfArtifactTool(self.settings))

    async def _handle_task_tool(
        self, args: ManageTaskArgs, ctx: ToolExecutionContext
    ) -> dict[str, Any]:
        async with self.db.session_factory() as session:
            repo = PersistenceRepository(session)
            if args.action == "create_subtask":
                subtask = await repo.create_task(
                    conversation_id=ctx.conversation_id,
                    user_request=args.title or "Subtask",
                    parent_task_id=ctx.task_id,
                )
                await repo.update_task(
                    subtask.id,
                    status=TaskStatus.READY,
                    execution_plan={"parameters": args.metadata},
                )
                return {"subtask_id": subtask.id, "status": TaskStatus.READY.value, "metadata": args.metadata}

            if args.action == "get_status" and args.target_task_id:
                task = await repo.get_task(args.target_task_id)
                if not task:
                    raise ValueError(f"Task '{args.target_task_id}' not found.")
                return {"task_id": task.id, "status": task.status, "plan": task.execution_plan}

            if args.action == "update_status" and args.target_task_id and args.status:
                new_status = TaskStatus(args.status.upper())
                task = await repo.update_task(args.target_task_id, status=new_status)
                if not task:
                    raise ValueError(f"Task '{args.target_task_id}' not found.")
                return {"task_id": task.id, "status": task.status}

            if args.action == "list_tasks":
                tasks = await repo.list_tasks_for_conversation(ctx.conversation_id)
                return {
                    "tasks": [
                        {
                            "task_id": t.id,
                            "parent_task_id": t.parent_task_id,
                            "request": t.user_request,
                            "status": t.status,
                            "plan": t.execution_plan,
                        }
                        for t in tasks
                    ]
                }

            raise ValueError(f"Invalid task action or missing arguments: {args.action}")

    async def startup(self) -> None:
        await self.db.init_models()
        async with self.db.session_factory() as session:
            repo = PersistenceRepository(session)
            recovered = await repo.recover_interrupted_tasks()
            if recovered:
                logger.warning(f"Recovered {recovered} interrupted task(s) from prior run.")

    async def process_user_message(
        self, conversation_id: str, content: str
    ) -> dict[str, Any]:
        async with self.db.session_factory() as session:
            repo = PersistenceRepository(session)
            conv = await repo.get_conversation(conversation_id)
            if not conv:
                raise KeyError(f"Conversation '{conversation_id}' does not exist.")

            await repo.add_message(conversation_id=conversation_id, role="user", content=content)
            task = await repo.create_task(conversation_id=conversation_id, user_request=content)

            cancel_event = asyncio.Event()
            self._cancel_events[task.id] = cancel_event

            try:
                reply = await self.loop.run(
                    repo=repo,
                    conversation_id=conversation_id,
                    task_id=task.id,
                    cancel_event=cancel_event,
                )
            finally:
                self._cancel_events.pop(task.id, None)

            updated_task = await repo.get_task(task.id)
            return {
                "conversation_id": conversation_id,
                "task_id": task.id,
                "task_status": updated_task.status if updated_task else TaskStatus.COMPLETED.value,
                "reply": reply,
            }

    async def cancel_task(self, task_id: str) -> bool:
        if task_id in self._cancel_events:
            self._cancel_events[task_id].set()
        async with self.db.session_factory() as session:
            repo = PersistenceRepository(session)
            task = await repo.get_task(task_id)
            if not task:
                return False
            if not TaskStatus(task.status).is_terminal:
                await repo.update_task(
                    task_id, status=TaskStatus.CANCELLED, failure_reason="Cancelled via API."
                )
            return True
