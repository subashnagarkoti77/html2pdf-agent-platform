from app.llm.base import LLMMessage, ToolCallRequest
from app.persistence.models import MessageRecord


class ContextWindowManager:
    """Manages token/message budgets while preserving valid tool-call message boundaries."""

    def __init__(self, max_messages: int = 24):
        self.max_messages = max_messages

    def build_llm_messages(
        self,
        system_prompt: str,
        records: list[MessageRecord],
        conversation_summary: str | None = None,
    ) -> list[LLMMessage]:
        messages: list[LLMMessage] = [LLMMessage(role="system", content=system_prompt)]

        if conversation_summary:
            messages.append(
                LLMMessage(
                    role="system",
                    content=f"Earlier conversation summary:\n{conversation_summary}",
                )
            )

        window = records[-self.max_messages :]
        # Ensure we do not start the sliced window on an orphaned 'tool' response
        while window and window[0].role == "tool":
            window.pop(0)

        for rec in window:
            parsed_calls = None
            if rec.tool_calls:
                parsed_calls = [ToolCallRequest(**tc) for tc in rec.tool_calls]
            messages.append(
                LLMMessage(
                    role=rec.role,  # type: ignore[arg-type]
                    content=rec.content,
                    tool_calls=parsed_calls,
                    tool_call_id=rec.tool_call_id,
                    name=rec.name,
                )
            )
        return messages
