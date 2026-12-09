from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class CreateConversationRequest(BaseModel):
    title: str = Field(default="HTML-to-PDF Session", max_length=255)


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: datetime


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=16000)


class AgentTurnResponse(BaseModel):
    conversation_id: str
    task_id: str
    task_status: str
    reply: str


class MessageItem(BaseModel):
    id: str
    role: str
    content: str | None
    created_at: datetime


class ConversationHistoryResponse(BaseModel):
    id: str
    title: str
    messages: list[MessageItem]


class TaskStatusResponse(BaseModel):
    id: str
    conversation_id: str
    parent_task_id: str | None
    user_request: str
    status: str
    execution_plan: dict[str, Any] | None
    current_step: int
    result_summary: str | None
    failure_reason: str | None
    started_at: datetime
    completed_at: datetime | None
