from fastapi import APIRouter, Depends, HTTPException, status

from app.agent.orchestrator import AgentOrchestrator
from app.api.dependencies import get_orchestrator, verify_auth
from app.api.schemas import (
    AgentTurnResponse,
    ConversationHistoryResponse,
    ConversationResponse,
    CreateConversationRequest,
    MessageItem,
    SendMessageRequest,
    TaskStatusResponse,
)
from app.persistence.repositories import PersistenceRepository

router = APIRouter(prefix="/api", dependencies=[Depends(verify_auth)])


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest,
    orchestrator: AgentOrchestrator = Depends(get_orchestrator),
):
    async with orchestrator.db.session_factory() as session:
        repo = PersistenceRepository(session)
        conv = await repo.create_conversation(title=body.title)
        return ConversationResponse(id=conv.id, title=conv.title, created_at=conv.created_at)


@router.post("/conversations/{conversation_id}/messages", response_model=AgentTurnResponse)
async def send_message(
    conversation_id: str,
    body: SendMessageRequest,
    orchestrator: AgentOrchestrator = Depends(get_orchestrator),
):
    try:
        result = await orchestrator.process_user_message(conversation_id, body.content)
        return AgentTurnResponse(**result)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/conversations/{conversation_id}", response_model=ConversationHistoryResponse)
async def get_conversation(
    conversation_id: str,
    orchestrator: AgentOrchestrator = Depends(get_orchestrator),
):
    async with orchestrator.db.session_factory() as session:
        repo = PersistenceRepository(session)
        conv = await repo.get_conversation(conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        msgs = await repo.get_messages(conversation_id)
        return ConversationHistoryResponse(
            id=conv.id,
            title=conv.title,
            messages=[
                MessageItem(id=m.id, role=m.role, content=m.content, created_at=m.created_at)
                for m in msgs
                if m.role in {"user", "assistant"} and m.content
            ],
        )


@router.get("/tasks/{task_id}", response_model=TaskStatusResponse)
async def get_task(
    task_id: str,
    orchestrator: AgentOrchestrator = Depends(get_orchestrator),
):
    async with orchestrator.db.session_factory() as session:
        repo = PersistenceRepository(session)
        task = await repo.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")
        return TaskStatusResponse(
            id=task.id,
            conversation_id=task.conversation_id,
            parent_task_id=task.parent_task_id,
            user_request=task.user_request,
            status=task.status,
            execution_plan=task.execution_plan,
            current_step=task.current_step,
            result_summary=task.result_summary,
            failure_reason=task.failure_reason,
            started_at=task.started_at,
            completed_at=task.completed_at,
        )


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    orchestrator: AgentOrchestrator = Depends(get_orchestrator),
):
    cancelled = await orchestrator.cancel_task(task_id)
    if not cancelled:
        raise HTTPException(status_code=404, detail="Task not found.")
    return {"task_id": task_id, "cancelled": True}


@router.get("/tools")
async def list_tools(orchestrator: AgentOrchestrator = Depends(get_orchestrator)):
    return {"tools": orchestrator.tool_registry.list_tools()}
