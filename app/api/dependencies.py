from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.agent.orchestrator import AgentOrchestrator
from app.config import settings

bearer_scheme = HTTPBearer(auto_error=False)


async def verify_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> None:
    expected_token = request.app.state.orchestrator.settings.api_bearer_token
    if not expected_token:
        return
    if not credentials or credentials.credentials != expected_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Bearer token.",
        )

def get_orchestrator(request: Request) -> AgentOrchestrator:
    return request.app.state.orchestrator
