# GitMetrics

> Developer productivity and engineering workflow analytics platform that turns GitHub activity into actionable cycle time, code review latency and delivery bottleneck insights, with a built-in AI assistant.

[![React](https://img.shields.io/badge/Frontend-React%20%2B%20Vite-61dafb.svg)](https://reactjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%20%2B%20pgvector-336791.svg)](https://www.postgresql.org/)

---

## Overview

GitMetrics collects pull request, review and issue data from GitHub repositories through the GitHub REST API, stores it in PostgreSQL, computes engineering workflow metrics in SQL and Python, and presents them in a dark-themed React dashboard. It is designed to expose process-level bottlenecks (for example slow first reviews or long post-review merge times), not to rank individual developers.

The app runs locally. Each user has an isolated workspace of tracked repositories, and a one-click read-only demo account is available for exploring the product.

## Features

- **GitHub repository analytics.** Ingests public repositories through the GitHub REST API v3 and extracts PR, review and issue timelines, with pagination, rate-limit handling and idempotent upserts.
- **PR cycle and review metrics.** Average PR cycle time, time to first review, post-review merge time and issue resolution time.
- **Delivery bottleneck detection.** Highlights review bottlenecks, slow merges and slow issue resolution per repository.
- **Velocity trends.** Merged-PR cycle times over time with a rolling 3-PR moving average, filterable by all time, 7, 30 or 90 days, or a custom date range.
- **Activity heatmap.** PR creation counts by day of week and four-hour time block.
- **Multi-repository dashboard.** Overview, Bottlenecks, Trends and Heatmap views with shared repository and date filters.
- **Per-user isolation.** Repository ownership is enforced server-side, so each account sees and configures only its own repositories.
- **Authentication.** Argon2id password hashing, HS256 JWT bearer tokens, and rate-limited signup and login.
- **Read-only demo account.** One-click demo login with five pre-loaded repositories; all write actions are rejected by the server.
- **Ask GitMetrics assistant.** An in-app chatbot that explains how to use the dashboard, answers questions about the codebase through retrieval, and answers questions about your own metrics through read-only, account-scoped tools.

---

## System Architecture

```mermaid
graph TD
    Browser["Browser"] --> SPA["React SPA (Vite)"]
    SPA -->|"/api/* (Bearer JWT or demo session)"| API["FastAPI backend"]
    API --> Auth["Auth: Argon2id + JWT"]
    API --> Metrics["Metrics (SQL views and Python)"]
    API --> Assistant["Ask GitMetrics assistant"]
    Collector["GitHub collector (run locally)"] -->|"REST API v3"| GitHub["GitHub"]
    Collector --> DB[("PostgreSQL + pgvector")]
    Metrics --> DB
    Auth --> DB
    Assistant -->|"Exact vector search + read-only tools"| DB
    Assistant -->|"Chat and embedding requests"| LLM["OpenRouter (OpenAI-compatible API)"]
```

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | React 18, Vite, Recharts, Lucide icons, custom CSS design system |
| Backend | Python, FastAPI, Starlette |
| Database | PostgreSQL 12+ with the `pgvector` extension |
| Security | Argon2id, PyJWT, rate limiting |
| Assistant | LlamaIndex, pgvector, OpenRouter (OpenAI-compatible chat and embeddings) |

---

## Getting Started

### Prerequisites

- PostgreSQL 12+ with the `pgvector` extension available
- Python 3.9+
- Node.js and npm
- Optional: a GitHub personal access token (for collecting repositories), and an OpenRouter API key (for the assistant)

### 1. Clone and configure

```bash
git clone <repository-url> GitMetrics
cd GitMetrics
cp .env.example .env
```

Edit `.env`:

- `DATABASE_URL` to point at your local PostgreSQL database
- `JWT_SECRET_KEY`: generate one with `openssl rand -hex 32`
- To enable the assistant, set `LLM_API_KEY`, `LLM_MODEL`, `EMBEDDING_MODEL` and `EMBEDDING_DIM`

`.env` is gitignored. Never commit it.

### 2. Create the database

```bash
createdb gitmetrics
psql gitmetrics -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

Then set `DATABASE_URL=postgresql:///gitmetrics` in `.env`. GitMetrics requires PostgreSQL and fails at startup if `DATABASE_URL` is missing or invalid. The backend creates its tables on first start.

### 3. Install dependencies and run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd frontend && npm install && cd ..

./run.sh
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000

Create an account on the signup page, then add GitHub repositories from the dashboard.

---

## Collecting GitHub Data

Repositories can be added from the dashboard, or collected from the command line. A GitHub token raises the API limit to 5,000 requests per hour.

```bash
export GITHUB_TOKEN='<your-token>'
python -m backend.collector github/advisory-database --limit=300 --issues-limit=200
```

Collection rules:

- Pull requests are limited to the most recent closed PR records (`--limit`).
- Issues are limited to the most recent non-PR issues (`--issues-limit`).
- Closed-without-merge PRs have no merge time and are excluded from cycle-time averages.
- Only human reviews set the first-review time; bot reviews are ignored.
- PRs without a human review stay `NULL` in review-time metrics instead of counting as zero.
- When a repository has no merged PRs or no closed issues yet, the dashboard and assistant say so instead of showing `0.0 hrs`.

---

## Demo Account

The login page has a **Try demo account** button. It creates an opaque, HttpOnly server-side session (24 hours) for a read-only user whose password hash is random and never shown. The demo workspace contains five repositories:

| Repository | Data source |
| :--- | :--- |
| `devpulse-org/Backend-API` | Seeded sample data (labeled "Sample data" in the UI) |
| `devpulse-org/Payments-Service` | Seeded sample data (labeled "Sample data" in the UI) |
| `github/advisory-database` | Collected from the GitHub API |
| `interviewstreet/hiring-agent` | Collected from the GitHub API |
| `octocat/Hello-World` | Collected from the GitHub API |

The demo account (`demo@gitmetrics.invalid`) can only be entered through the demo button. Signup and password login reject that email, and repository add or remove and other write actions return `403`. The assistant stays available with stricter rate limits.

To provision the demo account after the repositories are loaded:

```bash
python -m backend.seed_demo
```

The script is insert-only and idempotent. It creates the demo user with an unusable random password hash and links the five repositories through `repository_owners` using `ON CONFLICT DO NOTHING`. It never updates or deletes existing rows or changes other users.

---

## Ask GitMetrics Assistant

Ask GitMetrics is the chat widget inside the app. It combines:

- **Retrieval over the source code.** Approved project files are split into chunks, embedded and stored in pgvector. Questions about how the app works retrieve the closest chunks by exact vector search.
- **A short product guide** loaded into the system prompt (pages, cards and metric definitions).
- **Read-only, account-scoped tools** (`get_metrics_summary`, `get_repository_metrics`, `list_my_repositories`) that the model can call through function calling. The user identity comes from the verified session or token, never from the request body.
- **Streaming responses** over server-sent events.
- **Guardrails:** authentication required, per-user and global rate limits stored in PostgreSQL (stricter for the demo user), generic client-facing error messages, bounded conversation history, and prompt-injection defenses that treat retrieved text, tool output and user messages as untrusted data.

The chat widget tells users that messages and relevant context may be sent to a third-party AI provider. Output is capped at `LLM_MAX_TOKENS` (default `1500`).

### Building the index

The embedding model and dimension must match the values used to build the index. The indexer runs a secret scan and applies source-file exclusions before embedding, records source line ranges, and retries rate-limited batches. Preview the approved corpus, then build the index:

```bash
set -a; . ./.env; set +a
python -m backend.assistant.index --dry-run
python -m backend.assistant.index
```

The indexer rebuilds only its own `data_assistant_chunks` table. Index metadata stores the embedding model and dimension, and a mismatch prevents startup or retrieval. Re-index after changing the embedding model or dimension, or after significant code changes.

### Evaluation

With the API server and a seeded test database available:

```bash
python -m eval.eval_chat
```

The evaluation covers product guidance, retrieval metadata, account-scoped tools, tenant isolation, prompt-injection defenses, rate limiting and long streamed answers. It uses only accounts with test markers and an isolated repository fixture. Results depend on the model and provider availability.

---

## Environment Variables

All variables go in `.env` (see `.env.example`).

| Variable | Description | Default / Example |
| :--- | :--- | :--- |
| `DATABASE_URL` | PostgreSQL connection URI (required) | `postgresql:///gitmetrics` |
| `JWT_SECRET_KEY` | Secret for signing JWTs, at least 32 characters (required) | generate with `openssl rand -hex 32` |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime in minutes (1 to 1440) | `60` |
| `APP_ENV` | Application environment mode | `development` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated allowed frontend origins | local dev origins |
| `GITHUB_TOKEN` | GitHub personal access token for collection | unset |
| `DEMO_ACCOUNT_EMAIL` | Demo account email | `demo@gitmetrics.invalid` |
| `DEMO_ACCOUNT_NAME` | Demo account display name | `Demo User` |
| `LLM_BASE_URL` | OpenAI-compatible chat API base URL | `https://openrouter.ai/api/v1` |
| `LLM_MODEL` | Chat model identifier | a model enabled on your OpenRouter account |
| `LLM_API_KEY` | Provider API key (backend only) | unset |
| `LLM_FALLBACK_MODEL` | Optional fallback chat model | unset |
| `LLM_MAX_TOKENS` | Output token budget per model call | `1500` |
| `EMBEDDING_BASE_URL` | Embedding API base URL; falls back to `LLM_BASE_URL` | unset |
| `EMBEDDING_MODEL` | Embedding model identifier | e.g. `openai/text-embedding-3-small` |
| `EMBEDDING_DIM` | Embedding vector length; must match the model | `1536` |
| `EMBEDDING_API_KEY` | Embedding key; falls back to `LLM_API_KEY` | unset |
| `CHAT_USER_RPM` | Per-user chat requests per minute | `20` |
| `CHAT_USER_DAILY_CAP` | Per-user chat requests per day | `100` |
| `CHAT_DEMO_USER_RPM` | Demo-user chat requests per minute | `5` |
| `CHAT_DEMO_USER_DAILY_CAP` | Demo-user chat requests per day | `25` |
| `CHAT_GLOBAL_DAILY_CAP` | Global chat requests per day | `200` |

---

## Security

- **Authentication.** Passwords are hashed with Argon2id. Access tokens are HS256 JWTs with `sub`, `iat` and `exp` claims, stored in the browser and sent as `Authorization: Bearer ...`. Demo sessions use an HttpOnly, SameSite=Lax cookie whose value is stored only as a SHA-256 hash.
- **Tenant separation.** Analytics endpoints verify repository ownership through `repository_owners`. The user is always derived from the verified session or token.
- **Read-only demo.** Write endpoints reject the demo account on the server, not only in the UI.
- **Secrets stay out of source control.** `.env`, database files, dumps and backups are gitignored. The assistant indexer excludes secrets and sensitive files before sending anything to the embedding provider.
- **Assistant safety.** The assistant has no raw-SQL access, only three read-only tools, and returns generic error messages to clients.

---

## Testing

Backend tests:

```bash
source .venv/bin/activate
python -m pytest backend/tests/ -v
```

Frontend tests:

```bash
cd frontend
npm test
```

Production build of the frontend:

```bash
cd frontend
npm run build
```

---

## Project Structure

```text
GitMetrics/
├── backend/
│   ├── main.py            FastAPI app and REST endpoints
│   ├── db.py              PostgreSQL access layer
│   ├── schema.sql         Database schema
│   ├── metrics.sql        Workflow metrics view
│   ├── collector.py       GitHub REST API collector
│   ├── auth_tokens.py     JWT creation and validation
│   ├── passwords.py       Argon2id password hashing
│   ├── rate_limiting.py   Login and signup rate limiting
│   ├── seed_demo.py       Demo account provisioning
│   └── assistant/         Ask GitMetrics: chat, retrieval, tools, limits, indexer
├── frontend/              React + Vite dashboard and chat widget
├── eval/                  Assistant evaluation suite
├── run.sh                 Starts backend and frontend for local development
└── .env.example           Environment variable template
```
