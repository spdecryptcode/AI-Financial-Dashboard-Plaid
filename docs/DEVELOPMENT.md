# Development Guide

Local development setup, environment configuration, and verification checklist.

---

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Docker Desktop | 4.x+ | Required for all services |
| Docker Compose | v2 | Included with Docker Desktop |
| Python | 3.11+ | Backend dev outside Docker |
| Node.js | 18+ | Frontend dev outside Docker |
| Ollama | Latest | Only needed for local dev without Docker |

---

## Quick Start (Docker — Recommended)

```bash
# 1. Clone and enter project
git clone <repo>
cd AI_FinancialDashboard

# 2. Copy env file and fill in required values
cp .env.example .env

# 3. Start all services
docker-compose up --build

# 4. Run database migrations
docker-compose exec backend alembic upgrade head

# 5. Open the app
open http://localhost:3000
```

Docker Compose starts 6 services in order:
1. `postgres` — PostgreSQL 16
2. `redis` — Redis 7
3. `ollama` — Ollama LLM server
4. `ollama_init` — One-shot: pulls `llama3.1:8b` + `qwen2.5:14b` (can take 10–20 minutes on first run)
5. `backend` — FastAPI + APScheduler (waits for `ollama_init` healthcheck)
6. `frontend` — Next.js dev server

---

## Environment Variables

Copy `.env.example` to `.env` and fill in the values below.

```bash
# ─────────────────────────────────────────────
# Plaid API
# ─────────────────────────────────────────────
PLAID_CLIENT_ID=your_plaid_client_id
PLAID_SECRET=your_plaid_sandbox_secret
PLAID_ENV=sandbox                          # sandbox | development | production

# ─────────────────────────────────────────────
# Database
# ─────────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/finance
# Used internally by Docker Compose services:
# postgresql+asyncpg://postgres:postgres@postgres:5432/finance

# ─────────────────────────────────────────────
# LLM
# ─────────────────────────────────────────────
LLM_PROVIDER=ollama                        # ollama | vllm
OLLAMA_BASE_URL=http://ollama:11434        # http://localhost:11434 outside Docker
VLLM_BASE_URL=http://localhost:8080        # Only used when LLM_PROVIDER=vllm
OLLAMA_KEEP_ALIVE=5m                       # Keep models loaded in memory

# ─────────────────────────────────────────────
# Redis
# ─────────────────────────────────────────────
REDIS_URL=redis://redis:6379               # redis://localhost:6379 outside Docker

# ─────────────────────────────────────────────
# Security
# ─────────────────────────────────────────────
SECRET_KEY=change_me_to_a_32_byte_random_string
# Used for AES-256 encryption of Plaid access tokens at rest.
# Generate: python -c "import secrets; print(secrets.token_hex(32))"
```

### Getting Plaid Sandbox Credentials

1. Sign up at [dashboard.plaid.com](https://dashboard.plaid.com)
2. Go to **Team Settings → Keys**
3. Copy **Sandbox** `client_id` and `secret`
4. Set `PLAID_ENV=sandbox`

Sandbox test credentials: username `user_good`, password `pass_good` in the Plaid Link modal.

---

## Database Migrations

```bash
# Apply all migrations
docker-compose exec backend alembic upgrade head

# Create a new migration after editing models.py
docker-compose exec backend alembic revision --autogenerate -m "description"

# Rollback one step
docker-compose exec backend alembic downgrade -1

# Show migration history
docker-compose exec backend alembic history
```

After `alembic upgrade head`, confirm all 24 tables exist:
```bash
docker-compose exec postgres psql -U postgres -d finance -c "\dt"
```

Confirm `transactions` partitioning:
```bash
docker-compose exec postgres psql -U postgres -d finance -c "\d+ transactions"
```

---

## Running Services Individually (Without Docker)

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Start FastAPI + APScheduler
uvicorn api.main:app --reload --port 8000
```

Ensure PostgreSQL, Redis, and Ollama are running locally and `.env` has `localhost` URLs.

### Frontend

```bash
cd frontend
npm install
npm run dev           # http://localhost:3000
```

Set `NEXT_PUBLIC_API_URL=http://localhost:8000` in `frontend/.env.local`.

---

## Daily Scheduler Pipeline

The APScheduler runs these jobs automatically each day. You can trigger them manually for testing:

```bash
# Trigger full manual sync (all Plaid connections)
curl -X POST http://localhost:8000/api/sync

# Check sync log
docker-compose exec postgres psql -U postgres -d finance \
  -c "SELECT sync_type, status, records_synced, started_at FROM plaid_sync_log ORDER BY started_at DESC LIMIT 10;"
```

| Time | Job | Function |
|---|---|---|
| 6:00 AM | Plaid sync | `plaid_sync_all()` |
| 6:05 AM | Normalization + rule engine | `run_normalization()` |
| 6:10 AM | Spending analytics | `run_spending_analytics()` |
| 6:12 AM | Net worth + investments (parallel) | `run_networth_engine()`, `run_investment_engine()` |
| 6:15 AM | Retirement simulation | `run_retirement_simulator()` |
| 6:18 AM | LangGraph: InsightAgent + AlertAgent (parallel) | Orchestrator with `trigger="scheduled_daily"` |
| 6:25 AM | CategorizationAgent (remaining unknowns) | Agent run via orchestrator |

---

## Connecting a Bank Account (Plaid Link)

1. Navigate to `http://localhost:3000/settings`
2. If no connections exist, the page shows **"Connect a Bank Account"**
3. Click the button → Plaid Link modal opens
4. Use test credentials: username `user_good`, password `pass_good`
5. Select any institution and confirm
6. After success, `POST /api/plaid/exchange-token` is called automatically
7. An initial sync is queued immediately

Verify the connection was stored:
```bash
# Should show institution name + linked_at; access_token should be ciphertext
docker-compose exec postgres psql -U postgres -d finance \
  -c "SELECT institution_name, linked_at, length(access_token) as token_len_chars FROM plaid_connections;"
```

---

## Verification Checklist

Run these checks after initial setup to confirm the system is working end-to-end.

### Infrastructure
- [ ] `docker-compose up` — all 6 services show `healthy` or `running`
- [ ] `GET http://localhost:8000/health` → `{"status": "ok"}`
- [ ] `alembic upgrade head` → `\dt` shows all 24 tables
- [ ] `\d+ transactions` shows PARTITION BY RANGE(date)

### Plaid Link
- [ ] `POST /api/plaid/link-token` → returns `link_token`
- [ ] Complete Plaid Link in sandbox → `plaid_connections` row created
- [ ] Query `plaid_connections` directly → `access_token` is ciphertext, not a raw `access-sandbox-...` string
- [ ] `GET /api/plaid/connections` → returns institution name, **no** `access_token` field

### Sync & Normalization
- [ ] `POST /api/sync` → `plaid_sync_log` shows `status=success`
- [ ] `accounts` table populated; `transactions` table has rows
- [ ] `transactions_clean` populated; rule-engine-known merchants have `ai_category` set
- [ ] `subscriptions` table has detected recurring payments

### Analytics
- [ ] `daily_spending` rows exist
- [ ] `monthly_spending` rows exist
- [ ] `category_trends` rows exist

### Retirement Simulation
- [ ] `retirement_projection` rows exist
- [ ] `monte_carlo_results` rows exist
- [ ] Run simulation twice with unchanged profile → second run skips Monte Carlo (check `agent_run_log` notes or `monte_carlo_results.computed_at`)
- [ ] Change `savings_rate_target` in `user_profile` and re-run → new Monte Carlo rows created

### LangGraph Agents
- [ ] Daily trigger runs → `agent_run_log` has entries for all 4 sub-agents
- [ ] InsightAgent + AlertAgent show overlapping `started_at` timestamps (parallel execution)
- [ ] `financial_insights` table populated; rows with `is_verified=true` and `is_verified=false` both confirmed
- [ ] `alerts` table populated

### Hallucination Protection
- [ ] **Category allowlist**: force-insert unknown category name via SQL → `write_category` rejects it (or stores `"uncategorized"`)
- [ ] **Confidence threshold**: simulate low-confidence result (< 0.75) → stored as `"uncategorized"`
- [ ] **Figure auditor**: manually corrupt a `data_snapshot` value → re-run InsightAgent → `is_verified=false` on that insight
- [ ] **Retirement figures**: `success_probability` in insight matches `monte_carlo_results.success_count / simulation_count`
- [ ] **Recursion limit**: craft a query that would cause infinite routing → graph terminates with `status=timeout` in `agent_run_log`

### Performance
- [ ] `GET /api/net-worth` twice → second call served from Redis cache (no DB query in logs)
- [ ] `POST /api/sync` → Redis cache invalidated → third call hits DB

### Real-time Chat
- [ ] `POST /api/chat` → response `Content-Type: text/event-stream`
- [ ] Tokens stream progressively, not all at once
- [ ] Restart backend → `POST /api/chat` with same `thread_id` → conversation history preserved (PostgresSaver)

### Frontend
- [ ] `/settings` shows "Connect a Bank Account" when no connections exist
- [ ] After connecting → redirects to dashboard overview
- [ ] `/retirement` renders Monte Carlo fan chart + scenario comparison
- [ ] `/chat` streams tokens as they arrive

---

## Logs

```bash
# Backend logs (FastAPI + APScheduler + agents)
docker-compose logs -f backend

# Check agent run history
docker-compose exec postgres psql -U postgres -d finance \
  -c "SELECT agent_name, trigger_type, status, duration_ms, started_at FROM agent_run_log ORDER BY started_at DESC LIMIT 20;"

# Check insight verification rates
docker-compose exec postgres psql -U postgres -d finance \
  -c "SELECT is_verified, count(*) FROM financial_insights GROUP BY is_verified;"
```

---

## Useful psql Commands

```bash
# Connect to DB
docker-compose exec postgres psql -U postgres -d finance

# List all tables
\dt

# Describe a table
\d transactions

# Show partition structure
\d+ transactions

# Count rows per table
SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY n_live_tup DESC;
```

---

## Resetting the Database

```bash
# Drop and recreate (destructive — loses all data)
docker-compose exec postgres psql -U postgres -c "DROP DATABASE finance;"
docker-compose exec postgres psql -U postgres -c "CREATE DATABASE finance;"
docker-compose exec backend alembic upgrade head
```

---

## Switching to vLLM

Set `LLM_PROVIDER=vllm` and `VLLM_BASE_URL=http://your-vllm-host:8080` in `.env`.  
The `get_llm()` factory will use `ChatOpenAI(base_url=VLLM_BASE_URL)` instead of `ChatOllama`.  
Model names (`llama3.1:8b`, `qwen2.5:14b`) must match the models loaded on your vLLM server.
