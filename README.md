# AI Personal Finance & Retirement Planning Dashboard

A fully local, AI-powered personal finance system that connects to your bank accounts via Plaid, runs analytics automatically every morning, and surfaces insights through a Next.js dashboard. All AI runs locally — no data leaves your machine.

## What It Does

- Pulls bank, investment, and transaction data daily via Plaid
- Categorizes spending automatically (rule engine + local LLM fallback)
- Computes net worth, spending trends, and investment allocation in pure SQL — no LLM required for numbers
- Runs Monte Carlo retirement simulations
- Generates human-readable financial insights via local LLM
- Detects spending anomalies and alerts
- Provides a chat interface for natural language financial queries

## Architecture Overview

```
Plaid API
   │
   ▼
Plaid Ingestion Service  ──────────────────────────────────────────────────────┐
   │                                                                            │
   ▼                                                                            │
PostgreSQL 16                                                                   │
   │                                                                            │
   ├── Analytics Engines (pure SQL/Python)                                      │
   │   ├── Spending Engine      → daily_spending, monthly_spending              │
   │   ├── Net Worth Engine     → net_worth_history                             │
   │   └── Investment Engine   → portfolio_positions                            │
   │                                                                            │
   ├── Simulation Engine (numpy Monte Carlo)                                    │
   │   └── Retirement Simulator → retirement_projection, monte_carlo_results    │
   │                                                                            │
   └── LangGraph Agent System                                                   │
       ├── OrchestratorAgent   (supervisor, llama3.1:8b)                        │
       ├── CategorizationAgent (llama3.1:8b)                                    │
       ├── InsightAgent        (qwen2.5:14b)                                    │
       ├── AlertAgent          (llama3.1:8b)                                    │
       └── RetirementAgent     (qwen2.5:14b)                                    │
                                                                                │
FastAPI ─────────────────────────────────────────────────────────────────────── ┘
   │
Next.js 14 Dashboard
```

See [ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full system design.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy 2.x (asyncpg) |
| Database | PostgreSQL 16 |
| AI Agents | LangGraph 1.x, LangChain |
| Local LLM | Ollama (dev), vLLM (prod) |
| LLM Models | `llama3.1:8b`, `qwen2.5:14b` |
| Data Ingestion | Plaid API (`plaid-python`) |
| Simulation | NumPy, SciPy (Monte Carlo) |
| Scheduler | APScheduler |
| Cache | Redis 7 |
| Frontend | Next.js 14, TypeScript, Tailwind CSS, shadcn/ui, Recharts |
| Containerization | Docker, Docker Compose |

## Project Structure

```
AI_FinancialDashboard/
├── backend/               # FastAPI backend, agents, analytics
├── frontend/              # Next.js 14 dashboard
├── docker/                # Dockerfiles + ollama init script
├── docs/                  # Architecture, DB, API, Agent documentation
├── docker-compose.yml
└── .env.example
```

## Quick Start

### Prerequisites
- Docker Desktop (macOS/Linux)
- Plaid account (free Sandbox tier works)
- 16GB RAM recommended (for running both LLMs simultaneously)

### 1. Clone and configure
```bash
cp .env.example .env
# Fill in PLAID_CLIENT_ID, PLAID_SECRET, SECRET_KEY
```

### 2. Start all services
```bash
docker-compose up
```
This starts PostgreSQL, Redis, Ollama, pulls LLM models (`llama3.1:8b` + `qwen2.5:14b`), and starts the backend and frontend. Model download is ~14GB total — first startup takes time.

### 3. Run database migrations
```bash
docker-compose exec backend alembic upgrade head
```

### 4. Connect your bank
Open [http://localhost:3000/settings](http://localhost:3000/settings) and click **Connect a Bank Account** to go through the Plaid Link flow.

### 5. Open the dashboard
[http://localhost:3000](http://localhost:3000)

Data syncs automatically every morning at 6:00 AM. To sync immediately:
```bash
curl -X POST http://localhost:8000/api/sync
```

## Daily Pipeline Schedule

| Time | Job |
|---|---|
| 6:00 AM | Plaid sync (accounts, transactions, balances, investments) |
| 6:05 AM | Transaction normalization + rule-based categorization |
| 6:10 AM | Spending analytics (daily/monthly aggregations) |
| 6:12 AM | Net worth + investment engine |
| 6:15 AM | Retirement simulation (Monte Carlo) |
| 6:18 AM | AI insights + anomaly detection (parallel) |
| 6:25 AM | LLM categorization for unknown merchants |

## Documentation

| Doc | Description |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Full system architecture and design decisions |
| [DATABASE.md](docs/DATABASE.md) | All 24 database tables with fields and indexes |
| [AGENTS.md](docs/AGENTS.md) | LangGraph agent system, state, tools, hallucination protection |
| [API.md](docs/API.md) | All API endpoints with request/response shapes |
| [DEVELOPMENT.md](docs/DEVELOPMENT.md) | Local development setup, environment vars, testing |

## Security Notes

- Plaid `access_token` is AES-256 encrypted at rest and never returned in any API response
- All financial data stays local — no external AI APIs used
- See [DEVELOPMENT.md](docs/DEVELOPMENT.md) for auth configuration
