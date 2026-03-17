# System Architecture

## Design Principles

1. **Analytics are computed, not generated** — Numbers (net worth, spending totals, projections) come from SQL and Python engines. The LLM interprets and explains them, never computes them.
2. **LLM never writes directly to the database** — All agent outputs go through validated write tools that enforce Pydantic schemas before any DB write.
3. **Graceful degradation** — If Ollama is down or times out, all analytics endpoints still serve fresh data. Only the insights and chat are affected.
4. **Strictly local** — No OpenAI, Anthropic, or any external AI API. All inference runs on-device via Ollama (dev) or vLLM (prod).

---

## High-Level Data Flow

```
┌──────────────────────────────────────────────────────────────────────┐
│                          Daily Pipeline (6 AM)                       │
│                                                                      │
│  Plaid API ──► Ingestion ──► PostgreSQL ──► Analytics Engines        │
│                                    │              │                  │
│                                    │              ▼                  │
│                                    │        daily_spending           │
│                                    │        monthly_spending         │
│                                    │        net_worth_history        │
│                                    │        portfolio_positions      │
│                                    │              │                  │
│                                    │              ▼                  │
│                                    │        Simulation Engine        │
│                                    │        (Monte Carlo)            │
│                                    │              │                  │
│                                    └──────────────┤                  │
│                                                   ▼                  │
│                                          LangGraph Agents            │
│                                          (InsightAgent+AlertAgent)   │
│                                                   │                  │
│                                                   ▼                  │
│                                          financial_insights          │
│                                          alerts                      │
└──────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────┐
│                        User-Facing (On Demand)                       │
│                                                                      │
│  Next.js ──► FastAPI ──► PostgreSQL / Redis cache                    │
│                │                                                     │
│                └──► POST /api/chat ──► LangGraph (OrchestratorAgent) │
│                         │                      │                     │
│                         │              streams tokens via SSE        │
│                         ▼                                            │
│                    /api/scenarios ──► RetirementAgent                │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Module Breakdown

### Module 1 — Plaid Link + Data Ingestion (`backend/ingestion/`)

**Plaid Link flow** (one-time per institution):
1. Frontend calls `POST /api/plaid/link-token` → backend creates Plaid Link token
2. Plaid Link modal opens in browser → user authenticates with their bank
3. Plaid returns a `public_token` → frontend sends to `POST /api/plaid/exchange-token`
4. Backend exchanges for `access_token`, AES-256 encrypts it, stores in `plaid_connections`
5. Immediate sync triggered for the new connection

**Daily sync** (6:00 AM):
- `sync_accounts()` — upsert bank accounts
- `sync_transactions()` — cursor-based incremental sync (Plaid Transactions Sync API)
- `sync_balances()` — update current/available balances
- `sync_investments()` — upsert holdings

---

### Module 2 — Transaction Normalization (`backend/normalization/`)

Runs at 6:05 AM after sync.

```
Raw transactions
      │
      ▼
normalize_merchant()   ─── regex + lookup dict ──► "AMZN Mktp US*2F8S" → "Amazon"
      │
      ▼
apply_category_rules() ─── rule engine ──► known merchant → (category, confidence)
      │                                    unknown merchant → (None, 0.0)
      ▼
detect_duplicates()    ─── same amount+date+account → is_duplicate=true
      │
      ▼
detect_recurring()     ─── 28-35 day intervals → subscriptions table
      │
      ▼
transactions_clean     ─── ~70-80% categorized without LLM
      │
      └── remaining uncategorized → queued for CategorizationAgent (6:25 AM)
```

---

### Module 3 — Analytics Engines (`backend/analytics/`)

Pure SQL aggregation — no LLM. Runs 6:10–6:12 AM.

| Engine | Input | Output Tables |
|---|---|---|
| `spending_engine.py` | `transactions_clean` | `daily_spending`, `monthly_spending`, `category_trends` |
| `networth_engine.py` | `accounts`, `investments` | `net_worth_history`, `asset_summary`, `liability_summary` |
| `investment_engine.py` | `investments` | `portfolio_positions`, `investment_history`, `portfolio_allocation` |

---

### Module 4 — Simulation Engine (`backend/simulation/`)

Runs at 6:15 AM. Pure Python + NumPy.

**Retirement Projection** — deterministic compound growth:
```
projected_balance = current_savings × (1+r)^n + annual_contribution × [(1+r)^n - 1] / r
```

**Monte Carlo** (10,000 runs, vectorized with NumPy):
- Each run applies random annual returns drawn from N(expected_return, volatility)
- Tracks portfolio value year-by-year until retirement age
- `success_probability` = fraction of runs where balance > 0 at end
- Outputs p10/p25/p50/p75/p90 percentile distribution
- **Conditional skip**: if `current_savings` and `annual_contribution` haven't changed >1%, returns cached results

---

### Module 5 — LangGraph Agent System (`backend/agents/`, `backend/graph/`)

See [AGENTS.md](AGENTS.md) for full detail.

**Agent roles:**
- `OrchestratorAgent` — supervisor; routes to sub-agents; never answers directly
- `CategorizationAgent` — classifies unknown merchants
- `InsightAgent` — generates human-readable financial commentary
- `AlertAgent` — detects spending anomalies
- `RetirementAgent` — interprets projections and what-if scenarios

**Key design decisions:**
- All agents use `llm.with_structured_output(PydanticSchema)` — prevents free-form hallucinations
- `recursion_limit=10` prevents infinite routing loops
- `PostgresSaver` checkpointer persists conversation threads across restarts
- InsightAgent + AlertAgent run in parallel via LangGraph `Send` API during daily trigger
- 5-minute per-step timeout; on timeout, `agent_run_log.status = "timeout"` and pipeline continues

---

### Module 6 — FastAPI Layer (`backend/api/`)

- All DB operations use `AsyncSession` (asyncpg)
- Redis caches high-traffic read endpoints (1hr TTL, invalidated after daily job)
- `POST /api/chat` uses `StreamingResponse` + `astream_events` for token streaming
- `POST /api/scenarios` invokes RetirementAgent asynchronously

See [API.md](API.md) for all endpoints.

---

### Module 7 — Next.js Frontend (`frontend/`)

- App Router with 7 pages: Overview, Spending, Investments, Retirement, Alerts, Chat, Settings
- TanStack Query for data fetching and caching
- Recharts for all charts (line, bar, area, pie)
- shadcn/ui for UI components
- `/settings` — Plaid Link connection management
- `/chat` — streams LLM responses token-by-token via SSE

---

## Infrastructure

```
docker-compose.yml
├── postgres:16        port 5432  — finance DB + LangGraph checkpoint tables
├── redis:7            port 6379  — API cache, tool result cache, scheduler state
├── ollama             port 11434 — LLM serving (Llama 3.1 8B + Qwen 2.5 14B)
├── ollama_init        one-shot   — pulls models before backend starts
├── backend            port 8000  — FastAPI + APScheduler
└── frontend           port 3000  — Next.js dev server
```

### Redis Usage

| Use | TTL | Invalidated by |
|---|---|---|
| `GET /api/net-worth` response | 1 hour | Daily job completion |
| `GET /api/spending-summary` response | 1 hour | Daily job completion |
| `get_net_worth` tool result | 5 minutes | — |
| `get_portfolio_value` tool result | 5 minutes | — |
| APScheduler job state | persistent | — |

---

## LLM Strategy

| Agent | Model | Reason |
|---|---|---|
| OrchestratorAgent | `llama3.1:8b` | Simple routing decisions only |
| CategorizationAgent | `llama3.1:8b` | Pattern matching, high volume |
| InsightAgent | `qwen2.5:14b` | Multi-step numerical analysis |
| AlertAgent | `llama3.1:8b` | Threshold detection |
| RetirementAgent | `qwen2.5:14b` | Probability interpretation + narrative |

**Switching Ollama → vLLM (production)**: Set `LLM_PROVIDER=vllm` and `VLLM_BASE_URL` in `.env`. The `get_llm()` factory in `config.py` handles the swap with zero code changes.

---

## Hallucination Protection

| Layer | Mechanism |
|---|---|
| Structured output | `llm.with_structured_output(PydanticSchema)` on all agents |
| Category allowlist | `CategoryOutput` uses `Literal[...]` enum — no invented categories |
| VERIFIED DATA block | System prompt injects raw analytics figures before generation |
| Figure auditor | `validators.py` cross-checks `referenced_figures` vs `data_snapshot` (>5% deviation → `is_verified=false`) |
| Confidence threshold | CategorizationAgent: confidence < 0.75 → stored as "uncategorized" |
| Write tools | LLM output validated by Pydantic before any DB write |
| Audit trail | `data_snapshot JSONB` in `financial_insights` stores exactly what data was passed to LLM |

---

## Security

- **Plaid access_token**: AES-256 encrypted at rest. Never returned in API responses. Never logged.
- **Decryption**: Only `get_decrypted_access_token()` in `plaid_link.py` decrypts — internal use only.
- **Auth**: JWT Bearer tokens protect all endpoints.
- **Input validation**: `/api/chat` input limited to 2,000 chars; control characters stripped.
- **Prompt injection defense**: System prompt instructs agents to ignore requests that attempt to override their role.
