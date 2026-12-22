# GitMetrics

> Developer productivity and engineering workflow analytics platform that turns GitHub activity into actionable cycle time, code review latency, and team delivery bottleneck insights.

[![Production Readiness](https://img.shields.io/badge/status-production--ready-success.svg)](#deployment-guide)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![React](https://img.shields.io/badge/Frontend-React%20%2B%20Vite-61dafb.svg)](https://reactjs.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%20%2F%20Neon-336791.svg)](https://neon.tech/)

---

## Live Demo

> [!NOTE]
> **Free-Tier Cold Start Note**: The demo backend is hosted on Render's free tier. If the service has been idle, it may take approximately 45–60 seconds to spin up on the first request. The frontend features a truthful, animated wake-up status indicator so visitors know the backend is warming up rather than failing.

---

## Recruiter Demo

Click **Try demo account** to create an opaque, HttpOnly server-side session. The demo
account has a randomly generated password hash that is never displayed or stored in
source configuration.

The demo workspace contains exactly five repositories:

| Repository | Data source |
|---|---|
| `devpulse-org/Backend-API` | Seeded sample data |
| `devpulse-org/Payments-Service` | Seeded sample data |
| `github/advisory-database` | Live GitHub API collection |
| `interviewstreet/hiring-agent` | Live GitHub API collection |
| `octocat/Hello-World` | Live GitHub API collection |

The first two repositories are explicitly labeled **Sample data** in the UI. They are
not real GitHub activity. The other three are collected locally from GitHub.
When a repository has no merged PRs or no closed issues yet, the dashboard and
assistant report that explicitly instead of showing `0.0 hrs`.

The demo account (`demo@gitmetrics.invalid`) is read-only and can only be entered via
**Try demo account**; signup and password login reject that email. Repository
add/remove and other mutating actions return `403` on the server. The assistant stays
available with stricter demo rate limits. Demo login is not a GitHub API operation
and does not depend on GitHub rate limits.

```bash
# Idempotently create the demo user and link the five repositories (insert-only)
python -m backend.seed_demo

# Advisory-database collection: run locally with a personal GitHub token
# Estimated maximum: 306 API calls (3 PR pages + 300 PR review calls +
# 2 issue pages + metadata), plus retries.
export GITHUB_TOKEN='your-token'
python -m backend.collector github/advisory-database --limit=300 --issues-limit=200
```

Collection rules:

- PRs are limited to the most recent 300 closed PR records.
- Issues are limited to the most recent 200 non-PR issues.
- Closed-without-merge PRs have `merged_at = NULL` and are excluded from cycle-time averages.
- Human reviews only set `first_reviewed_at`; bot-authored or bot-type reviews are ignored.
- PRs with no human review remain `NULL` in review-time metrics rather than using zero.

### Local database to Neon export/import

Collection must run locally. The deployed server must not collect GitHub data for demos.
Create a PostgreSQL-only dump of the shared analytics and linked repository tables:

```bash
pg_dump "$LOCAL_DATABASE_URL" \
  --no-owner --no-acl \
  --table=repositories \
  --table=developers \
  --table=pull_requests \
  --table=reviews \
  --table=issues \
  --table=repository_owners \
  --table=configured_repositories \
  --data-only --inserts \
  --file=devpulse-demo-data.sql

# Apply it to Neon only after reviewing the dump
psql "$PRODUCTION_DATABASE_URL" -v ON_ERROR_STOP=1 -f devpulse-demo-data.sql
```

Keep dumps outside Git or remove them immediately after loading; they can contain
database IDs and other operational data. Never put `GITHUB_TOKEN` or
`DATABASE_URL` in frontend variables or source control.

## Features

- **GitHub Repository Analytics**: Ingest public repositories via GitHub REST API v3, extracting granular PR, code review, and issue timelines.
- **PR Cycle & Review Metrics**: Track pull request cycle duration, initial review wait time, and post-approval merge latency.
- **Delivery Bottleneck Detection**: Identify review bottlenecks, slow merge queues, and stale PRs across single or multiple repositories.
- **Velocity Trends & Moving Averages**: Rolling 3-PR moving averages to track team velocity progression over 7, 30, and 90-day windows or custom date ranges.
- **Activity & Work-Life Heatmap**: 24/7 commit, review, and issue distribution grids highlighting unsustainable after-hours work patterns.
- **Strict Per-User Isolation**: Multi-tenant repository ownership model ensures accounts only view and configure their own tracked repositories.
- **Secure Authentication**: Argon2id password hashing, stateless HS256 JWT bearer tokens in `localStorage`, and in-memory rate-limited login/signup protection.
- **Recruiter Demo Mode**: 1-click "Try demo account" creates a server-side session for a seeded, read-only account with five repositories.

---

## System Architecture

```mermaid
graph TD
    subgraph Client
        Browser["User Web Browser"]
    end

    subgraph Vercel ["Vercel (Edge CDN & Frontend Hosting)"]
        SPA["React SPA (Vite Production Bundle)"]
        Rewrite["Vercel /api/* Rewrite Proxy"]
    end

    subgraph Render ["Render (Cloud Application Platform)"]
        FastAPI["FastAPI Python REST Backend"]
        Collector["GitHub REST API Collector"]
        Auth["Argon2id & JWT Auth Service"]
    end

    subgraph Neon ["Neon (Serverless Cloud PostgreSQL)"]
        Postgres[("PostgreSQL Database (SSL Required)")]
    end

    subgraph External ["External Services"]
        GitHubAPI["GitHub REST API v3"]
    end

    Browser -->|"HTTPS / Assets"| SPA
    Browser -->|"Relative /api/* Requests (Bearer JWT)"| Rewrite
    Rewrite -->|"Proxied HTTPS Requests"| FastAPI
    FastAPI --> Auth
    FastAPI --> Collector
    Collector -->|"Ingestion (Rate-limited)"| GitHubAPI
    FastAPI -->|"SSL Pool (DATABASE_URL)"| Postgres
```

---

## Technology Stack

| Layer | Technology | Description |
| :--- | :--- | :--- |
| **Frontend** | React 18, Vite 5 | SPA with Lucide icons and Recharts data visualizations |
| **Styling** | Vanilla CSS Design System | Custom dark theme with micro-interactions and liquid glass tokens |
| **Backend** | Python 3.9+, FastAPI, Starlette | High-performance asynchronous REST API |
| **Database** | PostgreSQL 12+ / Neon | Required relational database for local development and production |
| **Security** | Argon2id, PyJWT, Rate Limiting | Industry-standard password hashing and token expiration |
| **Deployment** | Vercel (SPA) + Render (API) | Cost-effective free-tier portfolio configuration |

---

## Environment Variables Reference

Never commit `.env` or production credentials to source control. Set variables in their respective platform dashboards:

### Backend Variables (Render / Local `.env`)

| Variable | Description | Required in Prod | Example / Default |
| :--- | :--- | :---: | :--- |
| `DATABASE_URL` | Neon PostgreSQL connection URI with SSL | **Yes** | `postgresql://user:pass@ep-name.region.aws.neon.tech/neondb?sslmode=require` |
| `JWT_SECRET_KEY` | Cryptographic secret for signing JWTs (>= 32 chars) | **Yes** | *Generate with `openssl rand -hex 32`* |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifespan in minutes | No | `60` |
| `APP_ENV` | Application environment mode | **Yes** | `production` (local default: `development`) |
| `CORS_ALLOWED_ORIGINS` | Comma-separated allowed frontend origins | **Yes** | `https://your-frontend-domain.vercel.app` |
| `GITHUB_TOKEN` | Optional GitHub personal access token (5,000 req/hr) | No | `ghp_...` |
| `DEMO_ACCOUNT_EMAIL` | Email for recruiter demo account | No | `demo@gitmetrics.invalid` |
| `DEMO_ACCOUNT_NAME` | Full name for recruiter demo account | No | `Demo User` |
| `LLM_BASE_URL` | OpenAI-compatible chat API base URL | No | OpenRouter API URL |
| `LLM_MODEL` | Chat model identifier | **Yes** | Set the model enabled for your OpenRouter account |
| `LLM_API_KEY` | Chat provider credential | **Yes** | Set in the backend environment only |
| `LLM_FALLBACK_MODEL` | Optional fallback chat model identifier | No | Unset by default |
| `LLM_MAX_TOKENS` | Maximum output-token budget per model call | No | `1500` |
| `EMBEDDING_BASE_URL` | Embedding API base URL; defaults to `LLM_BASE_URL` | No | Unset by default |
| `EMBEDDING_MODEL` | Embedding model identifier | **Yes** | Set the model enabled for your OpenRouter account |
| `EMBEDDING_DIM` | Measured embedding vector length | **Yes** | `1536` for the verified configured model |
| `EMBEDDING_API_KEY` | Embedding credential; falls back to `LLM_API_KEY` | No | Set in the backend environment only |
| `CHAT_USER_RPM` | Authenticated-user request limit per minute | No | `20` |
| `CHAT_USER_DAILY_CAP` | Authenticated-user daily request limit | No | `100` |
| `CHAT_DEMO_USER_RPM` | Demo-user request limit per minute | No | `5` |
| `CHAT_DEMO_USER_DAILY_CAP` | Demo-user daily request limit | No | `25` |
| `CHAT_GLOBAL_DAILY_CAP` | Global assistant request limit per day | No | `200` |

> [!CAUTION]
> `DATABASE_URL` contains database credentials and must **ONLY** be set in Render's backend environment settings. Never expose `DATABASE_URL`, JWT secrets, or GitHub tokens in Vercel or frontend code.

### Frontend Variables (Vercel Project Settings → Environment Variables)

| Variable | Description | Required in Prod | Example / Default |
| :--- | :--- | :---: | :--- |
| `BACKEND_ORIGIN` | Render backend origin URL (read by `frontend/vercel.ts` for `/api/*` rewrites; not exposed to browser bundle) | **Yes** | `https://your-backend-name.onrender.com` |

> [!NOTE]
> `BACKEND_ORIGIN` is used exclusively by Vercel's programmatic configuration (`frontend/vercel.ts`) at deployment/configuration time to set up edge rewrites from `/api/:path*` to your Render backend. It is **not** bundled into client-side JavaScript, and is neither a database secret nor a JWT key.

---

## Local Development Setup

GitMetrics requires **PostgreSQL 12+** with the **`pgvector`** extension (for the Ask GitMetrics vector store). It never falls back to SQLite.

### Option A: Quick Start (`./run.sh`)

#### 1. Clone & Configure Environment
```bash
git clone https://github.com/your-username/GitMetrics.git
cd GitMetrics
cp .env.example .env
```

Fill in `.env` with your local `DATABASE_URL`, a generated `JWT_SECRET_KEY` (`openssl rand -hex 32`), and your `LLM_API_KEY` / `LLM_MODEL` / `EMBEDDING_MODEL` / `EMBEDDING_DIM` values if you want to enable Ask GitMetrics. Never commit `.env`.

#### 2. Create the PostgreSQL Database & Enable `pgvector`
```bash
createdb devpulse
psql devpulse -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

Set `DATABASE_URL=postgresql:///devpulse` in `.env` for local Unix-socket access (or your full PostgreSQL URI for remote/managed databases like Neon).

#### 3. Install Dependencies & Run Both Servers
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd frontend && npm install && cd ..

# Starts FastAPI on http://127.0.0.1:8000 and Vite on http://localhost:5173
./run.sh
```

(Optional) Build the assistant code index after configuring your embedding settings:
```bash
python -m backend.assistant.index
```

(Optional) Seed the read-only demo account (`demo@gitmetrics.invalid`) once your repositories are loaded:
```bash
python -m backend.seed_demo
```

---

### Option B: Docker Compose (One-Command Startup)

Run the complete full-stack environment (PostgreSQL 15, FastAPI backend, React frontend) with a single command:

```bash
docker compose up --build
```

- **Frontend**: `http://localhost:5173`
- **Backend API**: `http://localhost:8000`
- **PostgreSQL Database**: `localhost:5432` (persistent data stored in named volume `pgdata`)

To stop the containers:
```bash
docker compose down
```

---

## Demo Account & Sample Data Tooling

To provide reviewers or recruiters with immediate access to benchmark metrics without requiring manual GitHub repository configuration:

### 1. Provision Demo Account (Owner-Run Only)
Set the optional demo email/name and run the idempotent seed:

```bash
export DEMO_ACCOUNT_EMAIL="demo@gitmetrics.invalid"
export DEMO_ACCOUNT_NAME="Demo User"

python -m backend.seed_demo
```

The seed is insert-only and idempotent: it creates a random unusable password hash for
the demo account (never printed, returned, or stored in config) and links the five
demo repositories via `repository_owners` using `ON CONFLICT DO NOTHING`. It never
updates or deletes existing rows or changes other users.

*Existing imports are safely skipped. Because of per-user repository isolation, other users registered on the platform cannot see these repositories.*

---

## Manual Deployment Guide

Follow these manual steps to deploy the free-tier production stack:

### Step 1: Deploy PostgreSQL Database on Neon
1. Log in to [Neon Console](https://console.neon.tech/) and create a new project (e.g. `gitmetrics-db`).
2. Copy the connection string. Ensure `sslmode=require` is present:
   ```text
   postgresql://<username>:<password>@ep-<id>.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```
3. Neon handles schema initialization automatically when the backend boots.

### Step 2: Deploy FastAPI Backend on Render
1. Create a free account at [Render](https://render.com/).
2. Select **New Web Service** and connect your GitHub repository.
3. Configure service details:
   - **Root Directory**: `.` (leave empty or set to root)
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r backend/requirements.txt`
   - **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
4. In **Environment Variables**, add:
   - `DATABASE_URL`: Your Neon connection string from Step 1.
   - `JWT_SECRET_KEY`: Long random string (`openssl rand -hex 32`).
   - `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`: `60`.
   - `APP_ENV`: `production`.
   - `CORS_ALLOWED_ORIGINS`: `https://your-frontend-subdomain.vercel.app`.
   - *(Optional)* `GITHUB_TOKEN`: For higher collection limits.
5. Deploy the service and note your public Render URL:
   `https://gitmetrics-api.onrender.com`

### Step 3: Deploy React Frontend on Vercel
1. Log in to [Vercel](https://vercel.com/) and click **Add New Project**.
2. Import your GitHub repository.
3. Configure project settings:
   - **Root Directory**: `frontend` *(REQUIRED: routes and `vercel.ts` programmatic configuration live in `frontend/`)*.
   - **Framework Preset**: `Vite`.
   - **Build Command**: `npm run build` *(executes `vite build`)*.
   - **Output Directory**: `dist`.
4. Add **Environment Variables** (in **Project Settings → Environment Variables**):
   - `BACKEND_ORIGIN`: `https://gitmetrics-api.onrender.com` (your deployed Render backend URL from Step 2).
     - *Note*: Evaluated programmatically by `frontend/vercel.ts` at deployment/configuration time to establish the `/api/:path*` rewrite proxy. This is **not** a database or JWT secret, and is not bundled into client JavaScript.
5. Click **Deploy**. Vercel will evaluate `frontend/vercel.ts`, configure the `/api/:path*` edge proxy to your Render backend, and deploy the Vite React SPA with client-side routing.

---

## Security Architecture

- **Server-Side Secret Isolation**: Database credentials (`DATABASE_URL`), JWT secret signing keys, and GitHub API tokens reside strictly on Render.
- **Client-Side Authorization**: The frontend retains only standard JWT bearer tokens stored in browser `localStorage`.
- **Rewrite Proxying**: Browser requests target same-origin relative paths (`/api/...`), forwarded by Vercel edge rewrites with full `Authorization: Bearer <token>` header preservation.
- **Strict Tenant Separation**: All analytics endpoints enforce user ownership verification through `repository_owners` joins.
- **No Wildcard CORS in Production**: Direct API access rejects wildcard origins (`*`) and validates against `CORS_ALLOWED_ORIGINS`.

---

## Ask GitMetrics Assistant

Ask GitMetrics combines OpenRouter chat completions with read-only, account-scoped metric tools and exact vector retrieval over approved source files. Its short product guide is loaded into the system prompt and is not indexed. Retrieved code and tool output are treated as untrusted data. The chat widget tells users that messages and relevant context may be sent to a third-party AI provider. Output is capped at `LLM_MAX_TOKENS` (default `1500`); the configured model is asked not to spend that budget on reasoning, and a response cut off by the provider gets one continuation attempt.

Configure the backend variables in the table above. Keep provider credentials in the backend environment; do not put them in the frontend or commit them. The embedding model and dimension must match the values used to build the index. The indexer checks its secret scan and source-file exclusions before embedding, records source line ranges, and retries rate-limited embedding batches.

After confirming the intended PostgreSQL database and the provider's data-handling terms, preview the approved corpus and then build the index:

```bash
set -a; . ./.env; set +a
python -m backend.assistant.index --dry-run
python -m backend.assistant.index
```

The indexer rebuilds only its `data_assistant_chunks` table. It does not truncate or alter `assistant_chunks_old_backup`. Metadata stores the embedding model and dimension; a mismatch prevents startup or retrieval. Re-index after changing the embedding model or dimension, and verify that the metadata matches before using chat.

Run the assistant evaluation with the API server and a seeded test database available:

```bash
python -m eval.eval_chat
```

The evaluation exercises product guidance, server-side retrieval metadata, account-scoped tools, tenant isolation, injection defenses, rate limiting, and long streamed answers. It selects only accounts with test markers and an isolated repository fixture; optional `EVAL_USER_ONE_ID`, `EVAL_USER_TWO_ID`, and `EVAL_PRIVATE_REPOSITORY` values can pin those fixtures. Provider free-tier or credit limits and model availability/rotation can affect live results.

---

## Testing & Quality Verification

### Backend Tests (pytest)

All backend unit and integration tests are collected and run with a single command:

```bash
source .venv/bin/activate
python -m pytest backend/tests/ -v
```

This runs:
- `test_auth_foundation.py` — Argon2id password hashing, users table migration
- `test_auth_api.py` — Signup/login, JWT tokens, rate limiting, email normalization
- `test_demo_account.py` — Demo user provisioning idempotency and schema validation
- `test_demo_data.py` — Demo data ingestion and per-user repository ownership isolation
- `test_repository_ownership.py` — Multi-tenant analytics scoping

### End-to-End API Suite (requires seeded database)

`backend/tests/test_api.py` is an integration suite that validates all REST endpoints against a live database with pre-seeded repository data. It is skipped by default in the `pytest` run:

```bash
# 1. Seed the database first (requires DEMO_ACCOUNT_* vars to be set)
python -m backend.create_demo_user
python -m backend.seed_demo_data

# 2. Run the full E2E suite
DEVPULSE_RUN_E2E=1 python -m pytest backend/tests/test_api.py -v

# Or run standalone (legacy):
python backend/tests/test_api.py
```

### Frontend Tests

```bash
cd frontend
npm test
```
