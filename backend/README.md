# Backend

FastAPI application with LangGraph agent system, APScheduler daily pipeline, and Plaid integration.

- **Framework**: FastAPI + uvicorn
- **Python**: 3.11+
- **Database**: PostgreSQL 16 via SQLAlchemy 2.x (asyncpg) + Alembic
- **Cache**: Redis 7
- **Agents**: LangGraph 1.1.2 with PostgresSaver checkpointer
- **LLM**: Ollama (llama3.1:8b + qwen2.5:32b) or vLLM

---

## Folder Structure

```
backend/
├── agents/
│   ├── state.py                  ← FinanceGraphState TypedDict
│   ├── orchestrator.py           ← Supervisor / router
│   ├── categorization_agent.py
│   ├── insight_agent.py
│   ├── alert_agent.py
│   ├── retirement_agent.py       ← Merged scenario + projection
│   ├── schemas.py                ← Pydantic structured output models per agent
│   ├── prompts.py                ← System prompt templates with VERIFIED DATA block
│   └── validators.py             ← Figure auditor + confidence threshold checker
├── graph/
│   └── finance_graph.py          ← StateGraph definition + PostgresSaver
├── tools/                        ← Plain @tool functions (no MCP)
│   ├── finance_tools.py
│   ├── analytics_tools.py
│   ├── investment_tools.py
│   ├── simulation_tools.py
│   ├── alert_tools.py
│   └── write_tools.py            ← Validated write: write_insight, write_alert, write_category
├── ingestion/
│   ├── plaid_client.py           ← Plaid SDK client setup
│   ├── plaid_link.py             ← create_link_token, exchange_public_token, get_decrypted_access_token
│   └── plaid_sync.py             ← sync_all_connections, cursor-based Transaction Sync
├── normalization/
│   └── transaction_cleaner.py    ← Rule engine pre-filter + normalization
├── analytics/
│   ├── spending_engine.py        ← Aggregates → daily_spending, monthly_spending, category_trends
│   ├── networth_engine.py        ← net_worth_history, asset_summary, liability_summary
│   └── investment_engine.py      ← portfolio_positions, investment_history, portfolio_allocation
├── simulation/
│   └── retirement_simulator.py   ← Deterministic projection + conditional Monte Carlo
├── api/
│   ├── main.py                   ← FastAPI app, CORS, router mounts
│   └── routers/
│       ├── networth.py
│       ├── spending.py
│       ├── investments.py
│       ├── retirement.py
│       ├── alerts.py
│       ├── insights.py
│       ├── scenarios.py
│       ├── chat.py               ← SSE streaming endpoint
│       ├── transactions.py
│       ├── sync.py
│       └── plaid.py              ← link-token, exchange-token, connections CRUD
├── db/
│   ├── base.py                   ← Async engine (asyncpg) + sync engine for scheduler
│   ├── models.py                 ← All 24 SQLAlchemy models + partitioning
│   └── migrations/               ← Alembic migrations
├── scheduler/
│   └── daily_jobs.py             ← AsyncIOScheduler + 7 cron jobs
├── config.py                     ← Pydantic Settings + get_llm() factory
└── requirements.txt
```

---

## Setup (Local, Without Docker)

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` at the project root and set:
- `DATABASE_URL` pointing to your local PostgreSQL
- `OLLAMA_BASE_URL=http://localhost:11434`
- `REDIS_URL=redis://localhost:6379`
- `SECRET_KEY` — 32-byte hex string (see DEVELOPMENT.md)

```bash
# Apply database migrations
alembic upgrade head

# Start the server
uvicorn api.main:app --reload --port 8000
```

---

## Key Files

### `config.py`

Pydantic `Settings` class reads all env vars. Also defines:

```python
def get_llm(size: Literal["8b", "14b"], temperature: float = 0.0) -> BaseChatModel
```

Returns `ChatOllama` or `ChatOpenAI(base_url=VLLM_BASE_URL)` based on `LLM_PROVIDER`. Always apply `httpx` timeout — the default for `ChatOllama` is no timeout, which silently hangs pipelines.

### `db/base.py`

- **Async engine** (asyncpg): used by all FastAPI route handlers via `AsyncSession`
- **Sync engine**: used by APScheduler workers (APScheduler is not async-native)

### `ingestion/plaid_link.py`

Handles the full Plaid Link OAuth flow:
- `create_link_token()` — calls Plaid `/link/token/create`
- `exchange_public_token(public_token)` — calls Plaid `/item/public_token/exchange`, encrypts `access_token` with AES-256, stores in `plaid_connections`
- `get_decrypted_access_token(connection_id)` — only function that decrypts; never logs or returns the token

### `agents/schemas.py`

All agents use `.with_structured_output(OutputSchema)`. Invalid LLM output raises `ValidationError` immediately — no silent bad writes.

### `tools/write_tools.py`

The only path through which agents write to the database. Runs validation and auditing before every write.

---

## Dependencies

See `requirements.txt`. Key packages:

```
langgraph==1.1.2
langchain-core==1.2.19
langchain-ollama==1.0.1
langgraph-checkpoint-postgres
fastapi
uvicorn[standard]
sqlalchemy>=2.0
asyncpg
alembic
plaid-python
numpy
scipy
apscheduler
redis[asyncio]
cryptography
```

---

## Running Tests

```bash
pytest tests/ -v
```

Test structure:
```
tests/
├── test_categorization.py    ← rule engine + allowlist validation
├── test_validators.py        ← figure auditor + confidence threshold
├── test_retirement.py        ← projection + Monte Carlo conditional skip
├── test_plaid_link.py        ← token encryption/decryption round-trip
└── test_api.py               ← endpoint smoke tests
```

---

## Migrations

```bash
# Auto-generate from model changes
alembic revision --autogenerate -m "add new column"

# Apply
alembic upgrade head

# Rollback
alembic downgrade -1
```
