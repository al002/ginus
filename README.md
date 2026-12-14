# Ginus

> A local-first desktop AI agent for research, knowledge work, and cross-tool execution.

Ginus is a personal AI agent that plans and completes multi-step tasks across local files, web sources, applications, and connected tools. 

![Ginus conversation workspace](docs/screenshots/conversation.png)

## Product capabilities

- **Agentic task execution** for research, writing, file operations, data analysis, and cross-tool workflows
- **Tool orchestration** across files, web search, webpages, local skills, MCP servers, and desktop capabilities
- **Grounded results** with source tracking, citations, artifacts, and explicit partial-result states
- **Local-first data custody** for sessions, credentials, conversation history, attachments, indexes, and checkpoints
- **Permission-scoped access** with workspace roots, session roots, approval flows, and immediate revocation
- **Provider-neutral model layer** with support for OpenAI-compatible endpoints and additional providers
- **Extensible execution** with retrieval, memory, scheduled tasks, multimodal inputs, and sub-agents

![Workspace and permissions](docs/screenshots/workspace.png)

## Architecture

```mermaid
flowchart LR
    A[React + TypeScript UI] <-->|HTTP / WebSocket| B[Tauri desktop host]
    B --> C[Python FastAPI sidecar]
    C --> D[LangGraph agent runtime]
    D --> E[Model provider adapters]
    D --> F[Tool and permission layer]
    F --> G[Files, web, skills, MCP, desktop tools]
    C --> H[(SQLite + JSONL + checkpoints)]
```

The runtime separates the desktop shell, local API, agent graph, model adapters, tool execution, and persistence.

![Provider and agent settings](docs/screenshots/settings.png)

## Technology stack

| Layer | Technologies |
| --- | --- |
| Desktop shell | Tauri 2, Rust |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4 |
| Local service | Python 3.13+, FastAPI, Uvicorn |
| Agent runtime | LangChain, LangGraph, Pydantic |
| Model integration | Provider adapters, OpenAI-compatible Chat Completions |
| Tooling | httpx, filesystem controls, web extraction, Tavily search, MCP |
| Persistence | SQLite, JSONL, LangGraph SQLite checkpoints |
| Quality | Pytest, TypeScript, Oxlint |

## Security and reliability

- Authorized roots constrain all file operations and reject traversal or unsafe links.
- Tool arguments, outputs, budgets, timeouts, and cancellation are enforced by the runtime.
- Web requests validate protocols, redirects, content types, and response limits.
- Local HTTP and WebSocket communication uses origin validation and sidecar authentication.
- Checkpoints support interruption recovery while preserving a consistent conversation history.
- External content and model output are treated as untrusted input.

## Getting started

### Prerequisites

- Python 3.13+
- Node.js and pnpm
- Rust and the Tauri platform prerequisites
- Credentials for the model provider and optional web-search provider

### Install and run

```bash
uv sync
pnpm --dir desktop install
pnpm --dir desktop desktop:dev
```

Configure providers and credentials in **Settings**, choose a workspace, and open a session.

### Development commands

```bash
pnpm --dir desktop build
pnpm --dir desktop lint
pnpm --dir desktop test
uv run pytest
```

## Project layout

```text
ginus/       Python sidecar, agent graph, API, persistence, and tools
desktop/     Tauri shell and React application
tests/       Backend and frontend tests
scripts/     Development utilities
```

## Design principles

- **Local custody** — the machine is the primary data and permission boundary.
- **Explicit authority** — every tool acts within a visible, revocable policy.
- **Provider neutrality** — agent behavior is independent of a model vendor.
- **Inspectability** — answers, sources, artifacts, and execution state remain reviewable.

## License

No license has been declared yet.
