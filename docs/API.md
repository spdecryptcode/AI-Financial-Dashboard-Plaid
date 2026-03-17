# API Reference

FastAPI backend. All endpoints under `/api/`. Full async with `asyncpg` + SQLAlchemy 2.x `AsyncSession`.

Base URL (local): `http://localhost:8000`

---

## Health

### `GET /health`

Returns service status.

**Response** `200`:
```json
{
  "status": "ok",
  "version": "1.0.0"
}
```

---

## Net Worth

### `GET /api/net-worth`

Returns the latest net worth snapshot.  
**Cache**: Redis, 1-hour TTL. Invalidated after daily sync job completes.

**Response** `200`:
```json
{
  "net_worth": 142500.00,
  "total_assets": 185000.00,
  "total_liabilities": 42500.00,
  "cash": 32000.00,
  "investments_value": 121000.00,
  "real_estate": 0.00,
  "other_assets": 32000.00,
  "as_of": "2025-01-15"
}
```

---

### `GET /api/net-worth/history`

Returns daily net worth snapshots for the requested window.

**Query params**:
| Param | Type | Default | Description |
|---|---|---|---|
| `days` | int | 90 | Number of days of history |

**Response** `200`:
```json
[
  { "date": "2025-01-15", "net_worth": 142500.00, "total_assets": 185000.00, "total_liabilities": 42500.00 },
  ...
]
```

---

## Spending

### `GET /api/spending-summary`

Monthly spending totals per category.  
**Cache**: Redis, 1-hour TTL.

**Query params**:
| Param | Type | Required | Description |
|---|---|---|---|
| `year` | int | Yes | e.g. 2025 |
| `month` | int | Yes | 1–12 |

**Response** `200`:
```json
{
  "year": 2025,
  "month": 1,
  "total": 3840.00,
  "by_category": {
    "groceries": 540.00,
    "dining": 340.00,
    "transport": 210.00,
    "subscriptions": 89.00
  }
}
```

---

### `GET /api/spending/trends`

Month-over-month category trends for the last 3 months.

**Response** `200`:
```json
[
  {
    "category": "dining",
    "year": 2025,
    "month": 1,
    "total_amount": 340.00,
    "prev_month_amount": 280.00,
    "pct_change": 21.5,
    "trend_direction": "up"
  },
  ...
]
```

---

## Accounts

### `GET /api/accounts`

Returns all linked accounts with current balances.

**Response** `200`:
```json
[
  {
    "id": "uuid",
    "institution_name": "Chase",
    "account_name": "Checking ••4242",
    "account_type": "checking",
    "current_balance": 12450.00,
    "available_balance": 12200.00,
    "currency": "USD",
    "is_active": true,
    "updated_at": "2025-01-15T06:05:22Z"
  },
  ...
]
```

---

## Transactions

### `GET /api/transactions`

Paginated transaction list with optional filters. Queries `transactions_clean` for normalized data.

**Query params**:
| Param | Type | Default | Description |
|---|---|---|---|
| `start` | date | 30 days ago | ISO date e.g. `2025-01-01` |
| `end` | date | today | ISO date |
| `category` | string | — | Filter by `ai_category` |
| `page` | int | 1 | Page number |
| `per_page` | int | 50 | Max 200 |

**Response** `200`:
```json
{
  "total": 247,
  "page": 1,
  "per_page": 50,
  "transactions": [
    {
      "id": "uuid",
      "date": "2025-01-14",
      "merchant_name": "Whole Foods",
      "normalized_merchant": "Whole Foods",
      "amount": 87.43,
      "ai_category": "groceries",
      "category_confidence": 0.97,
      "account_id": "uuid",
      "payment_channel": "in_store",
      "is_recurring": false
    },
    ...
  ]
}
```

---

## Investments

### `GET /api/investment-allocation`

Target vs actual portfolio allocation by asset class.

**Response** `200`:
```json
[
  {
    "asset_class": "equity",
    "actual_weight": 0.72,
    "target_weight": 0.70,
    "drift": 0.02,
    "value": 87120.00
  },
  ...
]
```

---

### `GET /api/portfolio`

Current holdings with unrealized gains.

**Response** `200`:
```json
{
  "total_value": 121000.00,
  "total_cost_basis": 98400.00,
  "total_unrealized_gain_loss": 22600.00,
  "positions": [
    {
      "symbol": "VTI",
      "name": "Vanguard Total Stock Market ETF",
      "quantity": 42.5,
      "current_price": 248.60,
      "market_value": 10565.50,
      "cost_basis": 9200.00,
      "unrealized_gain_loss": 1365.50,
      "weight": 0.087
    },
    ...
  ]
}
```

---

## Retirement

### `GET /api/retirement-projection`

Returns the current baseline retirement projection with Monte Carlo results.

**Response** `200`:
```json
{
  "projection": {
    "current_age": 32,
    "retirement_target_age": 65,
    "years_to_retirement": 33,
    "current_savings": 121000.00,
    "annual_contribution": 18000.00,
    "expected_return_pct": 0.07,
    "projected_balance": 2140000.00,
    "success_probability": 0.87,
    "monthly_retirement_income": 7133.33
  },
  "monte_carlo": {
    "percentile_10": 980000.00,
    "percentile_25": 1340000.00,
    "percentile_50": 1920000.00,
    "percentile_75": 2650000.00,
    "percentile_90": 3400000.00,
    "success_count": 8700,
    "failure_count": 1300,
    "simulation_count": 10000
  }
}
```

---

### `GET /api/scenarios`

Returns all previously computed scenarios.

**Response** `200`:
```json
[
  {
    "id": "uuid",
    "scenario_name": "Retire at 60",
    "scenario_type": "retire_early",
    "parameters": { "retire_age": 60 },
    "projected_balance": 1640000.00,
    "success_probability": 0.71,
    "monthly_retirement_income": 5466.67,
    "compared_to_baseline": {
      "balance_delta": -500000.00,
      "success_prob_delta": -0.16
    },
    "computed_at": "2025-01-15T06:15:00Z"
  },
  ...
]
```

---

### `POST /api/scenarios`

Run a new what-if scenario via `RetirementAgent`.

**Request body**:
```json
{
  "scenario_name": "Increase savings by $500/mo",
  "scenario_type": "increase_savings",
  "parameters": {
    "extra_monthly_savings": 500
  }
}
```

`scenario_type` options: `retire_early`, `increase_savings`, `reduce_spending`, `custom`

**Response** `200`:
```json
{
  "scenario_name": "Increase savings by $500/mo",
  "projected_balance": 2380000.00,
  "success_probability": 0.91,
  "monthly_retirement_income": 7933.33,
  "compared_to_baseline": {
    "balance_delta": 240000.00,
    "success_prob_delta": 0.04
  },
  "computed_at": "2025-01-15T14:22:00Z"
}
```

---

## Alerts

### `GET /api/alerts`

Returns unread, undismissed alerts, most recent first.

**Response** `200`:
```json
[
  {
    "id": "uuid",
    "alert_type": "spending_spike",
    "severity": "high",
    "title": "Dining spend up 210% this month",
    "description": "You've spent $340 on dining in January, compared to your 3-month average of $109.",
    "metadata": { "category": "dining", "current_amount": 340.00, "avg_amount": 109.00, "pct_increase": 211.9 },
    "is_read": false,
    "triggered_at": "2025-01-15T06:18:00Z"
  },
  ...
]
```

---

### `POST /api/alerts/{id}/read`

Mark an alert as read.

**Path params**: `id` — alert UUID

**Response** `200`:
```json
{ "id": "uuid", "is_read": true }
```

---

## Insights

### `GET /api/insights`

Returns valid (non-expired) LLM-generated insights. Filters out `valid_until < now`.

**Response** `200`:
```json
[
  {
    "id": "uuid",
    "insight_type": "spending",
    "category": "dining",
    "title": "Dining costs rising — consider cooking at home",
    "content": "Your dining spending increased 21.5% this month to $340...",
    "is_verified": true,
    "model_used": "qwen2.5:14b",
    "generated_at": "2025-01-15T06:18:00Z",
    "valid_until": "2025-01-16T06:00:00Z"
  },
  ...
]
```

> Insights with `is_verified=false` are included but the frontend renders a warning badge: "This insight could not be fully verified — review the numbers before acting."

---

## Chat

### `POST /api/chat`

**SSE streaming endpoint.** Opens a `text/event-stream` response. Tokens are emitted as they are generated by the LangGraph `astream_events` pipeline.

**Request body**:
```json
{
  "message": "How is my retirement progress looking?",
  "thread_id": "user-session-abc123"
}
```

`thread_id` is used by `PostgresSaver` to persist and restore conversation history. Use a consistent UUID per user session.

**Response** `200 text/event-stream`:
```
data: {"type": "token", "content": "Based"}
data: {"type": "token", "content": " on"}
data: {"type": "token", "content": " your"}
...
data: {"type": "done", "content": ""}
```

**Error event**:
```
data: {"type": "error", "content": "Agent timeout after 300s"}
```

---

## Sync

### `POST /api/sync`

Trigger a manual Plaid sync for all active connections. Runs the same pipeline as the 6:00 AM daily job.

Invalidates Redis cache for `/api/net-worth` and `/api/spending-summary` on completion.

**Response** `200`:
```json
{
  "status": "sync_started",
  "connections_queued": 2
}
```

---

## Plaid Link

### `POST /api/plaid/link-token`

Creates a short-lived Plaid link token for opening the Plaid Link modal.

Called by `PlaidLinkButton.tsx` before opening the Plaid modal.

**Response** `200`:
```json
{
  "link_token": "link-sandbox-abc123...",
  "expiration": "2025-01-15T15:00:00Z"
}
```

---

### `POST /api/plaid/exchange-token`

Exchanges the `public_token` returned by Plaid Link after the user connects an institution.

The `access_token` from Plaid is encrypted with AES-256 before storage. It is never returned in any API response.

**Request body**:
```json
{
  "public_token": "public-sandbox-abc123...",
  "institution_id": "ins_3",
  "institution_name": "Chase"
}
```

**Response** `200`:
```json
{
  "connection_id": "uuid",
  "institution_name": "Chase",
  "linked_at": "2025-01-15T14:00:00Z",
  "sync_status": "initial_sync_queued"
}
```

---

### `GET /api/plaid/connections`

Returns all active Plaid connections. `access_token` is never included.

**Response** `200`:
```json
[
  {
    "id": "uuid",
    "institution_name": "Chase",
    "institution_id": "ins_3",
    "is_active": true,
    "linked_at": "2025-01-10T10:00:00Z",
    "last_synced_at": "2025-01-15T06:05:00Z"
  },
  ...
]
```

---

### `DELETE /api/plaid/connections/{id}`

Remove a Plaid institution link. Sets `is_active=false` and clears the stored `access_token`.

**Path params**: `id` — connection UUID

**Response** `200`:
```json
{ "id": "uuid", "is_active": false }
```

---

## Error Responses

All errors return a standard shape:

```json
{
  "detail": "Human-readable error message"
}
```

| Status | Meaning |
|---|---|
| `400` | Bad request / validation error |
| `404` | Resource not found |
| `422` | Unprocessable entity (FastAPI validation) |
| `500` | Internal server error (see backend logs) |
| `503` | Plaid API unavailable |
