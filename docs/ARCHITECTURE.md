# Architecture & Milestone 2 Integration Guide

## System Overview
1. **Interfaces (`app/api/`, `scripts/cli.py`)**: FastAPI REST endpoints with Bearer auth and Rich interactive CLI.
2. **Orchestrator (`app/agent/orchestrator.py`)**: Manages lifecycle, startup crash recovery, cancellation tokens, and tool registration.
3. **Execution Loop (`app/agent/execution_loop.py`)**: Iterative reasoning loop with max-iteration guards, timeout limits, and `<untrusted_tool_output>` isolation.
4. **Tool Registry (`app/tools/`)**: Pydantic-validated tool definitions with workspace path traversal protection.
5. **Persistence (`app/persistence/`)**: Async SQLAlchemy models separating conversational history from task execution state.
