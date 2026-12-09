from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.agent.orchestrator import AgentOrchestrator
from app.api.routes import router
from app.config import settings
from app.llm.provider_factory import create_llm_provider
from app.observability.logging import setup_logging
from app.persistence.database import DatabaseManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    db = DatabaseManager(settings.database_url)
    llm = create_llm_provider(settings)
    orchestrator = AgentOrchestrator(settings=settings, db=db, llm=llm)
    await orchestrator.startup()
    app.state.orchestrator = orchestrator
    yield
    await db.dispose()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)
app.include_router(router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": settings.app_version}
