# Autonomous HTML-to-PDF Orchestration Agent

A modular, framework-free AI agent platform built from scratch in Python that orchestrates multi-turn conversations, task planning, and isolated HTML-to-PDF conversion using **gVisor (`runsc`)** and **headless Chromium (Playwright)**.

Rather than wrapping a high-level agent framework, the core reasoning loop, tool registry, state machine, and security boundaries are implemented directly with `asyncio`, `Pydantic`, `FastAPI`, and `SQLAlchemy`.

---

## Key Features

* **Custom Iterative Execution Loop:** Multi-step reasoning with hard guardrails (`MAX_AGENT_ITERATIONS`, execution timeouts, and task cancellation).
* **Bounded Parallel Tool Execution:** Executes independent tool calls concurrently via `asyncio.gather` with an `asyncio.Semaphore` concurrency cap.
* **Provider-Agnostic LLM Layer:** OpenAI-compatible abstraction supporting OpenAI, NVIDIA NIM (Nemotron), vLLM, and local inference servers with retry backoff.
* **gVisor-Isolated PDF Sandbox:** Every HTML-to-PDF render runs in an ephemeral, non-root, read-only container under `runsc` with `--network=none` to block SSRF and host-kernel escapes.
* **Persistent State & Crash Recovery:** Separates conversational history from task execution state in PostgreSQL (or SQLite for local dev) and automatically reconciles interrupted tasks on startup.
* **Security-First Design:** Strict workspace path-traversal confinement, Pydantic tool argument validation, secret-redacting structured JSON logs, and `<untrusted_tool_output>` XML boundaries against prompt injection.

---

## System Architecture

```mermaid
flowchart TD
    User["User (CLI / REST API)"] --> API["FastAPI / Rich CLI"]
    API --> Orch["Agent Orchestrator\n(Lifecycle, Cancellation, Crash Recovery)"]

    Orch --> Conv["Conversation & Context Manager\n(Sliding Window, History)"]
    Orch --> DB[("PostgreSQL / SQLite\nConversations, Messages, Tasks, Audit Logs")]
    Orch --> Loop["Agent Execution Loop\n(Max Iterations, Timeout, Semaphore)"]

    Loop <--> LLM["LLM Provider Abstraction\n(NVIDIA NIM / OpenAI / vLLM)"]
    Loop --> Reg["Tool Registry\n(Allowlist, Permissions, Pydantic Validation)"]

    Reg --> T1["Workspace Tools\n(list, info, read)"]
    Reg --> T2["Task & System Tools\n(subtasks, status, runtime)"]
    Reg --> T3["PDF Pipeline Tools\n(validate_html, render, verify_pdf)"]

    T3 --> Sandbox["Ephemeral gVisor Sandbox (runsc)\nPlaywright + Headless Chromium\n--network=none | --read-only | UID 10001"]
    Sandbox --> Artifacts["./artifacts/*.pdf"]
```

### Conversion Execution Flow

```mermaid
sequenceDiagram
    actor User
    participant Orch as AgentOrchestrator
    participant Loop as AgentExecutionLoop
    participant LLM as LLM Provider
    participant Tools as ToolRegistry
    participant Sandbox as gVisor + Chromium

    User->>Orch: "Validate & convert invoice.html to A4 Landscape PDF"
    Orch->>Loop: Create Task (PLANNING -> RUNNING)
    Loop->>LLM: Context + Tool Schemas
    LLM-->>Loop: Call validate_html("invoice.html")
    Loop->>Tools: Validate HTML (syntax, scripts, external URLs)
    Tools-->>Loop: Validation Result
    Loop->>LLM: Tool Result
    LLM-->>Loop: Call render_html_to_pdf(A4, Landscape)
    Loop->>Tools: Invoke RenderPdfSandboxTool
    Tools->>Sandbox: docker run --runtime=runsc --network=none ...
    Sandbox-->>Tools: JSON Result + PDF in ./artifacts
    Tools-->>Loop: Render Result
    Loop->>LLM: Tool Result
    LLM-->>Loop: Call validate_pdf_artifact("invoice.pdf")
    Loop->>Tools: Verify %PDF- header & size
    Tools-->>Loop: Verified
    Loop->>LLM: Tool Result
    LLM-->>Loop: Final Summary
    Loop-->>Orch: Task COMPLETED
    Orch-->>User: Verified PDF Path & Summary
```

---

## Project Structure

```text
agent-platform/
├── app/
│   ├── main.py                  # FastAPI entry point & lifespan hooks
│   ├── config.py                # Pydantic Settings & environment config
│   ├── agent/
│   │   ├── orchestrator.py      # Lifecycle, tool registration, recovery
│   │   ├── execution_loop.py    # Iterative loop with bounded parallelism
│   │   ├── reasoning.py         # System prompt & security boundaries
│   │   └── state.py             # TaskStatus state machine
│   ├── api/
│   │   ├── routes.py            # REST endpoints
│   │   ├── schemas.py           # Request/response models
│   │   └── dependencies.py      # Bearer token auth & DI
│   ├── conversation/
│   │   └── context.py           # Context window slicing
│   ├── llm/
│   │   ├── base.py              # BaseLLMProvider interface
│   │   ├── openai_compatible.py # OpenAI / NVIDIA NIM / vLLM adapter
│   │   └── provider_factory.py  # Provider factory
│   ├── persistence/
│   │   ├── database.py          # Async SQLAlchemy engine
│   │   ├── models.py            # ORM tables
│   │   └── repositories.py      # Data access & crash recovery
│   ├── tools/
│   │   ├── base.py              # BaseTool contract
│   │   ├── registry.py          # Allowlist, permissions, timeouts
│   │   └── implementations/
│   │       ├── file_tools.py    # Workspace-confined file tools
│   │       ├── task_tools.py    # Subtask & status management
│   │       ├── system_tools.py  # Runtime metadata
│   │       └── pdf_tools.py     # HTML validation, gVisor render, PDF verify
│   └── observability/
│       └── logging.py           # Structured JSON logger with secret redaction
├── sandbox-worker/
│   ├── Dockerfile               # Bookworm + Playwright Chromium (UID 10001)
│   ├── requirements.txt
│   └── render.py                # Isolated PDF renderer
├── scripts/
│   └── cli.py                   # Interactive Rich CLI
├── tests/                       # Pytest unit & API test suite
├── workspace/                   # Input HTML files
├── artifacts/                   # Generated PDF outputs
├── docker-compose.yml           # PostgreSQL 16 service
├── pytest.ini
├── .env.example
└── requirements.txt
```

---

## Prerequisites

* **Python 3.12+**
* **Docker & Docker Compose**
* **gVisor (`runsc`)** installed and registered as a Docker runtime on Linux

### Installing gVisor (`runsc`) on Ubuntu/Debian

```bash
sudo apt-get update && sudo apt-get install -y apt-transport-https ca-certificates curl gnupg
curl -fsSL https://gvisor.dev/archive.key | sudo gpg --dearmor -o /usr/share/keyrings/gvisor-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/gvisor-archive-keyring.gpg] https://storage.googleapis.com/gvisor/releases release main" \
  | sudo tee /etc/apt/sources.list.d/gvisor.list > /dev/null
sudo apt-get update && sudo apt-get install -y runsc
sudo runsc install
sudo systemctl restart docker

# Verify gVisor kernel
docker run --runtime=runsc --rm alpine uname -a
```

---

## Quick Start

### 1. Clone & Install Python Dependencies

```bash
git clone <your-repo-url>
cd agent-platform
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Start PostgreSQL

```bash
docker compose up -d
```

### 3. Build the Isolated PDF Sandbox Image

```bash
docker build -t html2pdf-sandbox:latest ./sandbox-worker
mkdir -p ./artifacts && chmod 777 ./artifacts
```

### 4. Configure Environment Variables

```bash
cp .env.example .env
```

Edit `.env` with your LLM provider and PostgreSQL connection string. Example for **NVIDIA NIM**:

```env
API_BEARER_TOKEN="dev-secret-token"
LLM_PROVIDER="nvidia_nim"
LLM_BASE_URL="https://integrate.api.nvidia.com/v1"
LLM_API_KEY="nvapi-your-key-here"
LLM_MODEL="nvidia/nemotron-3.5-super-vl-120b-a12b"
DATABASE_URL="postgresql+asyncpg://agent_user:agent_password@localhost:5432/agent_platform"
```

### 5. Run the Agent

**Interactive CLI:**

```bash
python -m scripts.cli
```

**FastAPI Server:**

```bash
uvicorn app.main:app --reload --port 8000
```

Open Swagger UI at `http://localhost:8000/docs` and authorize with `Bearer dev-secret-token`.

### 6. Run the Test Suite

```bash
pytest -v
```

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `POST` | `/api/conversations` | Create a new conversation session |
| `POST` | `/api/conversations/{id}/messages` | Send a user message and run the agent loop |
| `GET` | `/api/conversations/{id}` | Retrieve conversation history |
| `GET` | `/api/tasks/{task_id}` | Inspect task state, plan, and execution status |
| `POST` | `/api/tasks/{task_id}/cancel` | Cancel an active task |
| `GET` | `/api/tools` | List all registered tools and JSON schemas |

---

## Security Controls

* **Kernel Isolation:** Chromium runs inside gVisor (`--runtime=runsc`).
* **Network Isolation:** Containers run with `--network=none` plus Playwright route interception blocking non-`file://` requests.
* **Filesystem Confinement:** Input workspace is mounted `:ro`; container rootfs is `--read-only` with RAM-backed `tmpfs` for `/tmp` and `/dev/shm`.
* **Least Privilege:** Non-root container user (`UID 10001`), `--cap-drop=ALL`, `--security-opt=no-new-privileges`, and strict CPU/memory/PID caps.
* **Prompt Injection Mitigation:** File contents read by tools are wrapped in `<untrusted_tool_output>` tags before entering the LLM context.
