from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.state import TaskStatus
from app.persistence.models import (
    ConversationRecord,
    MessageRecord,
    TaskRecord,
    ToolExecutionRecord,
)


class PersistenceRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # --- Conversations ---
    async def create_conversation(self, title: str = "New Session") -> ConversationRecord:
        conv = ConversationRecord(title=title)
        self.session.add(conv)
        await self.session.commit()
        await self.session.refresh(conv)
        return conv

    async def get_conversation(self, conversation_id: str) -> ConversationRecord | None:
        res = await self.session.execute(
            select(ConversationRecord).where(ConversationRecord.id == conversation_id)
        )
        return res.scalar_one_or_none()

    async def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        tool_call_id: str | None = None,
        name: str | None = None,
    ) -> MessageRecord:
        msg = MessageRecord(
            conversation_id=conversation_id,
            role=role,
            content=content,
            tool_calls=tool_calls,
            tool_call_id=tool_call_id,
            name=name,
        )
        self.session.add(msg)
        await self.session.commit()
        await self.session.refresh(msg)
        return msg

    async def get_messages(self, conversation_id: str) -> list[MessageRecord]:
        res = await self.session.execute(
            select(MessageRecord)
            .where(MessageRecord.conversation_id == conversation_id)
            .order_by(MessageRecord.created_at.asc())
        )
        return list(res.scalars().all())

    # --- Tasks ---
    async def create_task(
        self, conversation_id: str, user_request: str, parent_task_id: str | None = None
    ) -> TaskRecord:
        task = TaskRecord(
            conversation_id=conversation_id,
            user_request=user_request,
            parent_task_id=parent_task_id,
            status=TaskStatus.CREATED.value,
        )
        self.session.add(task)
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def get_task(self, task_id: str) -> TaskRecord | None:
        res = await self.session.execute(select(TaskRecord).where(TaskRecord.id == task_id))
        return res.scalar_one_or_none()

    async def list_tasks_for_conversation(self, conversation_id: str) -> list[TaskRecord]:
        res = await self.session.execute(
            select(TaskRecord)
            .where(TaskRecord.conversation_id == conversation_id)
            .order_by(TaskRecord.started_at.desc())
        )
        return list(res.scalars().all())

    async def update_task(
        self,
        task_id: str,
        status: TaskStatus | None = None,
        execution_plan: dict[str, Any] | None = None,
        current_step: int | None = None,
        result_summary: str | None = None,
        failure_reason: str | None = None,
    ) -> TaskRecord | None:
        values: dict[str, Any] = {}
        if status is not None:
            values["status"] = status.value
            if status.is_terminal:
                values["completed_at"] = datetime.now(timezone.utc)
        if execution_plan is not None:
            values["execution_plan"] = execution_plan
        if current_step is not None:
            values["current_step"] = current_step
        if result_summary is not None:
            values["result_summary"] = result_summary
        if failure_reason is not None:
            values["failure_reason"] = failure_reason

        if values:
            await self.session.execute(update(TaskRecord).where(TaskRecord.id == task_id).values(**values))
            await self.session.commit()
        return await self.get_task(task_id)

    async def log_tool_execution(
        self,
        task_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        output: Any,
        success: bool,
        error: str | None = None,
    ) -> ToolExecutionRecord:
        rec = ToolExecutionRecord(
            task_id=task_id,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            arguments=arguments,
            output=output if isinstance(output, dict) else {"value": output},
            success=1 if success else 0,
            error=error,
        )
        self.session.add(rec)
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    async def get_tool_executions(self, task_id: str) -> list[ToolExecutionRecord]:
        res = await self.session.execute(
            select(ToolExecutionRecord)
            .where(ToolExecutionRecord.task_id == task_id)
            .order_by(ToolExecutionRecord.created_at.asc())
        )
        return list(res.scalars().all())

    async def recover_interrupted_tasks(self) -> int:
        active_states = [
            TaskStatus.CREATED.value,
            TaskStatus.PLANNING.value,
            TaskStatus.READY.value,
            TaskStatus.RUNNING.value,
            TaskStatus.WAITING_FOR_TOOL.value,
        ]
        res = await self.session.execute(
            update(TaskRecord)
            .where(TaskRecord.status.in_(active_states))
            .values(
                status=TaskStatus.FAILED.value,
                failure_reason="Interrupted by application restart before completion.",
                completed_at=datetime.now(timezone.utc),
            )
        )
        await self.session.commit()
        return res.rowcount or 0
