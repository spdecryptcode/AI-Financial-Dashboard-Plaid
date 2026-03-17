# Agent System

This project uses a **LangGraph 1.1.2 manual supervisor pattern** with one orchestrator and four specialized sub-agents. All agents run inside a single Python process — there is no separate MCP server. Tool functions are plain `@tool`-decorated LangChain functions.

---

## Architecture Overview

```
User Query / Scheduled Daily Trigger
              │
              ▼
    ┌─────────────────────┐
    │  OrchestratorAgent  │  qwen2.5:14b (temp=0.0)
    │  (supervisor node)  │  — routes work via handoff tools
    └────────┬────────────┘
             │  Command(goto=<agent>)
     ┌───────┼────────────────────┐
     ▼       ▼                    ▼
 CategorizationAgent  InsightAgent  AlertAgent  (InsightAgent + AlertAgent run in parallel via Send)
  llama3.1:8b           qwen2.5:14b  llama3.1:8b
     │                                │
     └──────────────┬─────────────────┘
                    ▼
            RetirementAgent
             qwen2.5:14b
             (on-demand or scheduled)
                    │
                    ▼
             Back to Orchestrator → END
```

**Persistent threads**: `PostgresSaver` checkpointer stores message history per `thread_id`. Restarting the backend does not lose conversation state.

**Recursion guard**: graph compiled with `recursion_limit=10`. If the orchestrator would cycle more than 10 times, the graph terminates and logs `status=timeout` to `agent_run_log`.

---

## LLM Factory

Defined in `backend/config.py`:

```python
def get_llm(size: Literal["8b", "14b"], temperature: float = 0.0) -> BaseChatModel:
    ...
```

| `size` | Model | Notes |
|---|---|---|
| `"8b"` | `llama3.1:8b` | Fast, pattern-matching tasks |
| `"14b"` | `qwen2.5:14b` | Reasoning-heavy tasks |

Switches between Ollama and vLLM based on `LLM_PROVIDER` env var. `httpx` timeout applied to `ChatOllama` (default is no timeout, which silently hangs pipelines).

---

## Graph State

Defined in `backend/agents/state.py`:

```python
class FinanceGraphState(TypedDict):
    messages:             Annotated[list[AnyMessage], add_messages]
    trigger:              str            # "scheduled_daily" | "user_query"
    query:                Optional[str]  # user's chat message
    date:                 str            # ISO date string for current run
    categorization_done:  bool
    insights:             list[dict]
    alerts:               list[dict]
    retirement_result:    Optional[dict]
    next:                 str            # next agent name
    error:                Optional[str]
```

---

## Graph Definition

Defined in `backend/graph/finance_graph.py`:

```
StateGraph(FinanceGraphState)
  checkpointer = PostgresSaver(conn)         ← persistent threads
  recursion_limit = 10                       ← prevents infinite routing loops

  Nodes:
    orchestrator                             ← supervisor
    categorization_agent
    insight_agent
    alert_agent
    retirement_agent
    handoff_tools                            ← ToolNode for Command() tools

  Edges:
    START → orchestrator
    orchestrator → tools_condition → handoff_tools | END
    handoff_tools → Command(goto=agent_name) ← dynamic routing
    insight_agent + alert_agent: parallel via Send during "scheduled_daily" trigger
    each sub-agent → orchestrator (back-edge for reporting + re-routing)

  Timeout: 5-minute per-step timeout; on timeout logs agent_run_log status=timeout
```

---

## Agents

### OrchestratorAgent

**File**: `backend/agents/orchestrator.py`  
**Model**: `get_llm("14b", temperature=0.0)` — deterministic routing  
**Role**: Supervisor. Decides which sub-agent to invoke and in what sequence based on `trigger` and context.

**Handoff tools** (return `Command(goto=<agent>)` from `langgraph.types`):
- `transfer_to_categorization_agent`
- `transfer_to_insight_agent`
- `transfer_to_alert_agent`
- `transfer_to_retirement_agent`

**Routing logic**:
- `trigger="scheduled_daily"` → categorization → then insight + alert in parallel
- `trigger="user_query"` → routes to whichever sub-agent is most relevant to the query
- After each sub-agent completes → returns to orchestrator for next routing decision

---

### CategorizationAgent

**File**: `backend/agents/categorization_agent.py`  
**Model**: `get_llm("8b", temperature=0.0)` — deterministic, reproducible classification  
**Structured output**: `CategoryOutput`  
**Only invoked for transactions the rule engine could not classify** (typically < 20–30% of volume)

**Tools**:
| Tool | File | Purpose |
|---|---|---|
| `get_transactions` | `finance_tools.py` | Fetch uncategorized transactions only |
| `write_category` | `write_tools.py` | Validate output + confidence before DB write |

**Hallucination protection**:
- `CategoryOutput.category` is a `Literal` type — only values from the allowlist are accepted
- `write_category` enforces confidence threshold (>= 0.75); stores `"uncategorized"` for low-confidence results

---

### InsightAgent

**File**: `backend/agents/insight_agent.py`  
**Model**: `get_llm("14b", temperature=0.3)` — varied prose, grounded on verified data  
**Structured output**: `InsightOutput`

**Tools**:
| Tool | File | Purpose |
|---|---|---|
| `monthly_spending_report` | `analytics_tools.py` | Monthly totals per category |
| `category_trends` | `analytics_tools.py` | Month-over-month trending |
| `get_net_worth` | `finance_tools.py` | Current net worth snapshot (Redis cached, 5-min TTL) |
| `get_portfolio_value` | `investment_tools.py` | Total investment value (Redis cached) |
| `write_insight` | `write_tools.py` | Runs figure auditor before writing |

**Hallucination protection**:
- System prompt includes `VERIFIED DATA` block: raw analytics figures prepended before generation
- `InsightOutput.referenced_figures` forces LLM to explicitly list every number it used
- `write_insight` calls `audit_insight_figures()` before DB write
- `financial_insights.is_verified=false` if any figure deviates > 5% → warning badge in frontend

---

### AlertAgent

**File**: `backend/agents/alert_agent.py`  
**Model**: `get_llm("8b", temperature=0.0)` — deterministic threshold detection  
**Structured output**: `AlertOutput`  
**Runs in parallel with InsightAgent** during `scheduled_daily` trigger via `Send` API

**Tools**:
| Tool | File | Purpose |
|---|---|---|
| `detect_spending_spike` | `alert_tools.py` | Compare category spend vs 30-day average |
| `detect_unusual_transactions` | `alert_tools.py` | Flag large unexpected charges |
| `subscription_detector` | `analytics_tools.py` | Detect new or changed recurring charges |
| `write_alert` | `write_tools.py` | Validate AlertOutput before DB write |

---

### RetirementAgent

**File**: `backend/agents/retirement_agent.py`  
**Model**: `get_llm("14b", temperature=0.1)` — low variance for financial projections  
**Structured output**: `RetirementOutput`  
**Merges scenario analysis and retirement projection** — previously these were two agents

**Tools**:
| Tool | File | Purpose |
|---|---|---|
| `run_retirement_projection_tool` | `simulation_tools.py` | Deterministic compound growth projection |
| `run_monte_carlo_tool` | `simulation_tools.py` | 10,000-run simulation (conditional skip if unchanged) |
| `run_financial_scenario_tool` | `simulation_tools.py` | What-if analysis vs baseline |
| `get_portfolio_value` | `investment_tools.py` | Current portfolio value (Redis cached) |

**Hallucination protection**:
- Numeric fields (`success_probability`, `projected_balance`, `monthly_retirement_income`) taken directly from simulation tool output — LLM generates only the narrative
- `RetirementOutput` Pydantic schema validates all numeric fields are within plausible bounds

---

## Hallucination Protection Layer

### `backend/agents/schemas.py`

Pydantic models used with `.with_structured_output()` on each LLM:

```python
class CategoryOutput(BaseModel):
    category: Literal[
        "groceries", "dining", "transport", "subscriptions",
        "utilities", "healthcare", "entertainment", "shopping",
        "travel", "income", "transfer", "uncategorized"
    ]
    confidence: float  # 0.0–1.0

class InsightOutput(BaseModel):
    title: str
    content: str
    referenced_figures: dict[str, float]  # e.g. {"dining_total": 340.00}

class AlertOutput(BaseModel):
    alert_type: str
    severity: Literal["low", "medium", "high"]
    title: str
    description: str
    metadata: dict

class RetirementOutput(BaseModel):
    success_probability: float
    projected_balance: float
    monthly_retirement_income: float
    narrative: str  # only field generated by LLM
```

Using `.with_structured_output()` means invalid output raises `ValidationError` immediately — there is no silent bad write to the database.

---

### `backend/agents/prompts.py`

Each agent's system prompt includes a `VERIFIED DATA` block populated before generation:

```
VERIFIED DATA — use only these numbers in your response:
  dining_total = 340.00
  savings_rate = 0.18
  net_worth = 142500.00
  ...

Do not invent or estimate figures. All dollar amounts must come from the data above.
```

This constrains LLM number generation to values that came from real DB queries.

---

### `backend/agents/validators.py`

Post-generation auditors. Called by `write_tools.py` before any DB write:

```python
def audit_insight_figures(insight: InsightOutput, data_snapshot: dict) -> bool:
    """
    Cross-checks each value in referenced_figures against data_snapshot.
    Returns True only if all values match within 5%.
    """

def validate_category_confidence(output: CategoryOutput, threshold: float = 0.75) -> str:
    """
    Returns output.category if confidence >= threshold.
    Returns "uncategorized" otherwise.
    """
```

---

### `backend/tools/write_tools.py`

The only path through which agents may write to the database:

| Function | Checks before writing |
|---|---|
| `write_insight` | Validates `InsightOutput` schema; runs `audit_insight_figures`; sets `is_verified` |
| `write_alert` | Validates `AlertOutput` schema; deduplicates against recent alerts |
| `write_category` | Validates `CategoryOutput` schema; enforces confidence threshold |

No agent has direct ORM/SQL access. All writes go through these functions.

---

## Tool Files

| File | Tools |
|---|---|
| `backend/tools/finance_tools.py` | `get_transactions`, `get_spending_summary`, `get_net_worth`, `get_accounts` |
| `backend/tools/analytics_tools.py` | `monthly_spending_report`, `subscription_detector`, `category_trends` |
| `backend/tools/investment_tools.py` | `get_portfolio_value`, `get_asset_allocation` |
| `backend/tools/simulation_tools.py` | `run_retirement_projection_tool`, `run_monte_carlo_tool`, `run_financial_scenario_tool` |
| `backend/tools/alert_tools.py` | `detect_spending_spike`, `detect_unusual_transactions` |
| `backend/tools/write_tools.py` | `write_insight`, `write_alert`, `write_category` |

`get_net_worth` and `get_portfolio_value` results are cached in Redis with a 5-minute TTL.
