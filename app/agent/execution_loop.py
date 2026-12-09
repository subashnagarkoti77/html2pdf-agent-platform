import asyncio
import json
import time
from typing import Callable

from app.agent.reasoning import SYSTEM_PROMPT
from app.agent.state import TaskStatus
from app.config import Settings
from app.conversation.context import ContextWindowManager
from app.llm.base import BaseLLMProvider, ToolCallRequest
from app.observability.logging import get_logger
from app.persistence.repositories import PersistenceRepository
from app.tools.base import ToolExecutionContext, ToolResult
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


class AgentExecutionLoop:
    def __init__(
        self,
        settings: Settings,
        llm: BaseLLMProvider,
        tool_registry: ToolRegistry,
        context_manager: ContextWindowManager,
        max_concurrent_tools: int = 3,
    ):
        self.settings = settings
        self.llm = llm
        self.tool_registry = tool_registry
        self.context_manager = context_manager
        self._tool_semaphore = asyncio.Semaphore(max_concurrent_tools)

    async def _invoke_with_limit(
        self,
        tc: ToolCallRequest,
        exec_ctx: ToolExecutionContext,
        cancel_event: asyncio.Event,
        progress_cb: Callable[[str], None] | None = None,
    ) -> ToolResult:
        if cancel_event.is_set():
            return ToolResult(success=False, error="Cancelled before tool execution.")

        async with self._tool_semaphore:
            if cancel_event.is_set():
                return ToolResult(success=False, error="Cancelled before tool execution.")
            if progress_cb:
                progress_cb(f"Executing tool: {tc.name}")
            return await self.tool_registry.invoke(tc.name, tc.arguments, exec_ctx)

    async def run(
        self,
        repo: PersistenceRepository,
        conversation_id: str,
        task_id: str,
        cancel_event: asyncio.Event,
        progress_cb: Callable[[str], None] | None = None,
    ) -> str:
        start_time = time.monotonic()
        await repo.update_task(task_id, status=TaskStatus.PLANNING)

        tool_schemas = self.tool_registry.get_openai_schemas()
        exec_ctx = ToolExecutionContext(
            conversation_id=conversation_id,
            task_id=task_id,
            workspace_dir=str(self.settings.resolved_workspace),
            max_file_read_bytes=self.settings.max_file_read_bytes,
        )

        for iteration in range(1, self.settings.max_agent_iterations + 1):
            if cancel_event.is_set():
                await repo.update_task(task_id, status=TaskStatus.CANCELLED, failure_reason="Cancelled by user.")
                return "Task execution was cancelled."

            if (time.monotonic() - start_time) > self.settings.max_execution_seconds:
                msg = f"Execution exceeded maximum timeout ({self.settings.max_execution_seconds}s)."
                await repo.update_task(task_id, status=TaskStatus.FAILED, failure_reason=msg)
                return msg

            await repo.update_task(task_id, status=TaskStatus.RUNNING, current_step=iteration)
            if progress_cb:
                progress_cb(f"Iteration {iteration}: Reasoning...")

            history = await repo.get_messages(conversation_id)
            conv = await repo.get_conversation(conversation_id)
            llm_messages = self.context_manager.build_llm_messages(
                system_prompt=SYSTEM_PROMPT,
                records=history,
                conversation_summary=conv.summary if conv else None,
            )

            try:
                response = await self.llm.generate(messages=llm_messages, tools=tool_schemas)
            except Exception as exc:
                err_msg = f"LLM provider error: {exc}"
                await repo.update_task(task_id, status=TaskStatus.FAILED, failure_reason=err_msg)
                return f"I encountered an error communicating with the language model: {exc}"

            serialized_calls = (
                [tc.model_dump() for tc in response.tool_calls] if response.tool_calls else None
            )
            await repo.add_message(
                conversation_id=conversation_id,
                role="assistant",
                content=response.content,
                tool_calls=serialized_calls,
            )

            if not response.tool_calls:
                final_text = response.content or "Task completed."
                await repo.update_task(
                    task_id,
                    status=TaskStatus.COMPLETED,
                    result_summary=final_text,
                )
                return final_text

            # Execute all tool calls from this turn concurrently (bounded by semaphore)
            await repo.update_task(task_id, status=TaskStatus.WAITING_FOR_TOOL)
            results = await asyncio.gather(
                *[
                    self._invoke_with_limit(tc, exec_ctx, cancel_event, progress_cb)
                    for tc in response.tool_calls
                ]
            )

            if cancel_event.is_set():
                await repo.update_task(
                    task_id, status=TaskStatus.CANCELLED, failure_reason="Cancelled during tool execution."
                )
                return "Task execution was cancelled."

            # Persist tool audit logs and tool messages sequentially
            for tc, tool_result in zip(response.tool_calls, results):
                await repo.log_tool_execution(
                    task_id=task_id,
                    tool_call_id=tc.id,
                    tool_name=tc.name,
                    arguments=tc.arguments,
                    output=tool_result.data,
                    success=tool_result.success,
                    error=tool_result.error,
                )

                payload_str = json.dumps(
                    {"success": tool_result.success, "data": tool_result.data, "error": tool_result.error}
                )
                if tool_result.untrusted_data:
                    payload_str = f"<untrusted_tool_output>\n{payload_str}\n</untrusted_tool_output>"

                await repo.add_message(
                    conversation_id=conversation_id,
                    role="tool",
                    content=payload_str,
                    tool_call_id=tc.id,
                    name=tc.name,
                )

        limit_msg = f"Stopped after reaching maximum iteration limit ({self.settings.max_agent_iterations})."
        await repo.update_task(task_id, status=TaskStatus.FAILED, failure_reason=limit_msg)
        return limit_msg
