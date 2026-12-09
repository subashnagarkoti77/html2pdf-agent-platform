import asyncio
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from app.agent.orchestrator import AgentOrchestrator
from app.config import settings
from app.llm.provider_factory import create_llm_provider
from app.persistence.database import DatabaseManager
from app.persistence.repositories import PersistenceRepository

console = Console()


async def interactive_chat() -> None:
    db = DatabaseManager(settings.database_url)
    llm = create_llm_provider(settings)
    orchestrator = AgentOrchestrator(settings=settings, db=db, llm=llm)
    await orchestrator.startup()

    async with db.session_factory() as session:
        repo = PersistenceRepository(session)
        conv = await repo.create_conversation(title="CLI Session")
        conv_id = conv.id

    console.print(
        Panel.fit(
            f"[bold cyan]{settings.app_name}[/bold cyan]\n"
            f"Conversation ID: [green]{conv_id}[/green]\n"
            f"Workspace: [yellow]{settings.resolved_workspace}[/yellow]\n"
            "Type [bold]exit[/bold] or [bold]quit[/bold] to leave.",
            title="Agent CLI",
        )
    )

    try:
        while True:
            user_input = console.input("\n[bold green]You > [/bold green]").strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break

            with console.status("[bold cyan]Agent reasoning & executing tools...[/bold cyan]"):
                result = await orchestrator.process_user_message(conv_id, user_input)

            console.print(f"[dim]Task ID: {result['task_id']} | Status: {result['task_status']}[/dim]")
            console.print(Markdown(result["reply"]))
    finally:
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(interactive_chat())
