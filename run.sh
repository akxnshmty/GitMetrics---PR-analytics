#!/usr/bin/env bash
# GitMetrics - Start Full Stack (FastAPI + React)

set -e

echo "=================================================="
echo "Starting GitMetrics Engineering Analytics Platform"
echo "=================================================="

# Load local configuration when present; copy .env.example to .env first.
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi
if [ -z "${DATABASE_URL:-}" ]; then
  echo "DATABASE_URL is required. GitMetrics only supports PostgreSQL; configure it in .env or the environment."
  exit 1
fi
if [ -z "${JWT_SECRET_KEY:-}" ]; then
  echo "JWT_SECRET_KEY is required. Copy .env.example to .env and set a development or deployment secret."
  exit 1
fi

# 1. Start FastAPI Backend
echo "--> Launching FastAPI Backend on http://localhost:8000..."
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload &
BACKEND_PID=$!

# Trap exit signals to terminate child background jobs
trap "kill $BACKEND_PID 2>/dev/null || true; exit" SIGINT SIGTERM EXIT

# Give FastAPI a moment to bind
sleep 2

# 2. Start React frontend
echo "--> Launching React Frontend on http://localhost:5173..."
cd frontend && npm run dev
