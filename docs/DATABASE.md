# Database Schema

PostgreSQL 16. All models defined in `backend/db/models.py`. Migrations managed by Alembic under `backend/db/migrations/`.

Run migrations:
```bash
docker-compose exec backend alembic upgrade head
```

---

## Table Index

| # | Table | Purpose |
|---|---|---|
| 1 | `user_profile` | User settings, income, retirement target |
| 2 | `accounts` | Plaid bank/investment accounts |
| 3 | `plaid_connections` | Encrypted Plaid access tokens per institution |
| 4 | `transactions` | Raw Plaid transactions (partitioned by month) |
| 5 | `transactions_clean` | Normalized, deduplicated transactions |
| 6 | `subscriptions` | Detected recurring payments |
| 7 | `investments` | Holdings from Plaid |
| 8 | `liabilities` | Loans, credit cards, mortgages |
| 9 | `net_worth_history` | Daily net worth snapshots |
| 10 | `asset_summary` | Asset breakdown by category (daily) |
| 11 | `liability_summary` | Liability breakdown by category (daily) |
| 12 | `daily_spending` | Spending aggregated by date + category |
| 13 | `monthly_spending` | Spending aggregated by year + month + category |
| 14 | `category_trends` | Month-over-month spending change per category |
| 15 | `portfolio_positions` | Current investment holdings with weights |
| 16 | `investment_history` | Daily portfolio value snapshots |
| 17 | `portfolio_allocation` | Target vs actual asset class weights |
| 18 | `retirement_projection` | Retirement simulation outputs |
| 19 | `monte_carlo_results` | 10,000-run Monte Carlo percentile distribution |
| 20 | `scenario_results` | What-if scenario outputs |
| 21 | `alerts` | Spending anomaly and financial alerts |
| 22 | `financial_insights` | LLM-generated insights with audit data |
| 23 | `plaid_sync_log` | Sync audit log per connection |
| 24 | `agent_run_log` | LangGraph agent execution log |

---

## Detailed Schema

### 1. `user_profile`

Stores the user's financial profile used by the retirement simulation and analytics engines.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| name | VARCHAR | Display name |
| birth_date | DATE | Used to compute current_age |
| retirement_target_age | INT | Default: 65 |
| monthly_income | DECIMAL(12,2) | Pre-tax monthly income |
| monthly_expense_budget | DECIMAL(12,2) | Target monthly spending budget |
| savings_rate_target | DECIMAL(5,4) | e.g. 0.20 for 20% |
| risk_tolerance | ENUM | conservative, moderate, aggressive |
| investment_horizon_years | INT | Years until planned retirement |
| created_at | TIMESTAMP | |
| updated_at | TIMESTAMP | |

---

### 2. `accounts`

One row per bank/investment account linked via Plaid.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| plaid_account_id | VARCHAR | UNIQUE — Plaid's account identifier |
| institution_name | VARCHAR | e.g. "Chase", "Fidelity" |
| account_name | VARCHAR | e.g. "Checking ••4242" |
| account_type | ENUM | checking, savings, investment, credit, loan |
| account_subtype | VARCHAR | Plaid subtype string |
| mask | VARCHAR(4) | Last 4 digits |
| current_balance | DECIMAL(12,2) | Updated on each sync |
| available_balance | DECIMAL(12,2) | May differ from current for pending |
| currency | VARCHAR(3) | Default: USD |
| is_active | BOOL | Default: true |
| created_at | TIMESTAMP | |
| updated_at | TIMESTAMP | |

---

### 3. `plaid_connections`

One row per institution linked via Plaid Link.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| item_id | VARCHAR | UNIQUE — Plaid item identifier |
| institution_id | VARCHAR | Plaid institution ID |
| institution_name | VARCHAR | e.g. "Bank of America" |
| access_token | VARCHAR | **AES-256 encrypted at rest. Never returned in API responses.** |
| cursor | VARCHAR | Transactions Sync cursor; updated after each successful sync |
| is_active | BOOL | Set false on DELETE /api/plaid/connections/{id} |
| linked_at | TIMESTAMP | When user completed Plaid Link flow |
| last_synced_at | TIMESTAMP | Updated after each successful sync |
| created_at | TIMESTAMP | |
| updated_at | TIMESTAMP | |

> **Security**: The `access_token` column is AES-256 encrypted using the `SECRET_KEY` environment variable. Decryption only occurs inside `plaid_link.get_decrypted_access_token()` — it is never surfaced in logs, API responses, or agent context.

---

### 4. `transactions`

Raw transactions from Plaid. **Partitioned by month** (`PARTITION BY RANGE (date)`) for query performance.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| plaid_transaction_id | VARCHAR | UNIQUE |
| account_id | UUID | FK → accounts |
| amount | DECIMAL(12,2) | Positive = debit (expense), negative = credit (income) |
| date | DATE | **Partition key** |
| name | VARCHAR | Raw Plaid merchant name (e.g. "AMZN Mktp US*2F8S92") |
| merchant_name | VARCHAR | Plaid-normalized merchant name |
| plaid_category | VARCHAR[] | Plaid's own category array |
| ai_category | VARCHAR | Set by rule engine first; LLM fallback for unknowns |
| category_confidence | DECIMAL(4,3) | 0.0–1.0 |
| is_pending | BOOL | Default: false |
| payment_channel | VARCHAR | online, in_store, other |
| location_city | VARCHAR | |
| location_state | VARCHAR(2) | |
| is_recurring | BOOL | Default: false |
| is_duplicate | BOOL | Default: false |
| notes | TEXT | Manual user notes |
| created_at | TIMESTAMP | |
| updated_at | TIMESTAMP | |

**Indexes:**
- `(date, ai_category)` — core analytics query pattern
- `(account_id, date)` — Plaid sync lookups

---

### 5. `transactions_clean`

Processed, normalized version of transactions. One-to-one with `transactions`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| transaction_id | UUID | UNIQUE FK → transactions |
| normalized_merchant | VARCHAR | e.g. "Amazon" |
| normalized_category | VARCHAR | Validated against VALID_CATEGORIES allowlist |
| amount_usd | DECIMAL(12,2) | Converted to USD |
| processed_at | TIMESTAMP | When normalization ran |

---

### 6. `subscriptions`

Recurring payments detected by the normalization engine (28–35 day interval pattern).

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| account_id | UUID | FK → accounts |
| merchant_name | VARCHAR | e.g. "Spotify", "Netflix" |
| category | VARCHAR | |
| amount | DECIMAL(12,2) | Typical charge amount |
| frequency | ENUM | weekly, monthly, yearly |
| last_charged_date | DATE | |
| next_expected_date | DATE | |
| is_active | BOOL | Default: true |
| detected_at | TIMESTAMP | |

---

### 7. `investments`

Investment holdings from Plaid. Updated on each sync.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| account_id | UUID | FK → accounts |
| plaid_security_id | VARCHAR | Plaid security identifier |
| symbol | VARCHAR(10) | Ticker symbol (e.g. AAPL) |
| name | VARCHAR | Security name |
| asset_type | VARCHAR | stock, etf, mutual_fund, crypto, bond |
| quantity | DECIMAL(16,6) | Number of shares/units |
| price | DECIMAL(12,4) | Current price per unit |
| value | DECIMAL(12,2) | quantity × price |
| cost_basis | DECIMAL(12,2) | Total cost paid |
| unrealized_gain_loss | DECIMAL(12,2) | value − cost_basis |
| as_of_date | DATE | Price date |
| created_at | TIMESTAMP | |

---

### 8. `liabilities`

Loans, credit card balances, mortgages.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| account_id | UUID | FK → accounts |
| liability_type | ENUM | credit_card, student_loan, mortgage, auto_loan, personal_loan |
| balance | DECIMAL(12,2) | Outstanding balance |
| minimum_payment | DECIMAL(12,2) | |
| interest_rate | DECIMAL(5,4) | Annual rate e.g. 0.0699 for 6.99% |
| due_date | DATE | Next payment due |
| as_of_date | DATE | |
| created_at | TIMESTAMP | |

---

### 9. `net_worth_history`

One row per day. Written by `networth_engine.py`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | UNIQUE. **Index on date.** |
| total_assets | DECIMAL(12,2) | Cash + investments + real estate + other |
| total_liabilities | DECIMAL(12,2) | Sum of all liability balances |
| net_worth | DECIMAL(12,2) | total_assets − total_liabilities |
| cash | DECIMAL(12,2) | Checking + savings balances |
| investments_value | DECIMAL(12,2) | Total investment account values |
| real_estate | DECIMAL(12,2) | Manually entered |
| other_assets | DECIMAL(12,2) | Manually entered |
| created_at | TIMESTAMP | |

---

### 10. `asset_summary`

Daily asset breakdown by category.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | |
| category | VARCHAR | cash, investments, real_estate, other |
| value | DECIMAL(12,2) | |
| percentage_of_total | DECIMAL(5,4) | e.g. 0.4200 for 42% |

---

### 11. `liability_summary`

Daily liability breakdown by category.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | |
| category | VARCHAR | credit_card, student_loan, mortgage, etc. |
| balance | DECIMAL(12,2) | |
| percentage_of_total | DECIMAL(5,4) | |

---

### 12. `daily_spending`

Spending aggregated by date and category. Written by `spending_engine.py`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | **Index on date.** |
| category | VARCHAR | |
| total_amount | DECIMAL(12,2) | |
| transaction_count | INT | |
| account_id | UUID | FK → accounts. Nullable (can be cross-account aggregate) |

**Constraint:** UNIQUE(date, category)

---

### 13. `monthly_spending`

Monthly aggregates. Primary source for the Spending dashboard page.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| year | INT | |
| month | INT | 1–12 |
| category | VARCHAR | |
| total_amount | DECIMAL(12,2) | |
| transaction_count | INT | |
| avg_daily_amount | DECIMAL(12,2) | total_amount / days_in_month |

**Constraint:** UNIQUE(year, month, category). **Index on (year, month).**

---

### 14. `category_trends`

Month-over-month spending change per category.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| category | VARCHAR | |
| year | INT | |
| month | INT | |
| total_amount | DECIMAL(12,2) | This month |
| prev_month_amount | DECIMAL(12,2) | Last month |
| pct_change | DECIMAL(6,2) | e.g. 21.50 for +21.5% |
| trend_direction | VARCHAR | up, down, stable |

**Constraint:** UNIQUE(year, month, category)

---

### 15. `portfolio_positions`

Current investment holdings with portfolio weights.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | Snapshot date |
| symbol | VARCHAR(10) | |
| asset_class | VARCHAR | equity, fixed_income, cash, alternative |
| quantity | DECIMAL(16,6) | |
| avg_cost | DECIMAL(12,4) | Average cost basis per unit |
| current_price | DECIMAL(12,4) | |
| market_value | DECIMAL(12,2) | quantity × current_price |
| weight | DECIMAL(5,4) | market_value / total_portfolio_value |

---

### 16. `investment_history`

Daily portfolio value with return metrics.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | UNIQUE |
| total_value | DECIMAL(12,2) | |
| daily_return | DECIMAL(12,2) | vs previous day |
| daily_return_pct | DECIMAL(6,4) | |
| total_return | DECIMAL(12,2) | vs cost basis |
| total_return_pct | DECIMAL(6,4) | |

---

### 17. `portfolio_allocation`

Target vs actual weights per asset class.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| date | DATE | |
| asset_class | VARCHAR | equity, fixed_income, cash, alternative |
| value | DECIMAL(12,2) | |
| target_weight | DECIMAL(5,4) | From user profile / default targets |
| actual_weight | DECIMAL(5,4) | Computed from portfolio_positions |
| drift | DECIMAL(5,4) | actual_weight − target_weight |

**Constraint:** UNIQUE(date, asset_class)

---

### 18. `retirement_projection`

Output of `retirement_simulator.run_retirement_projection()`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| computed_at | TIMESTAMP | |
| scenario_name | VARCHAR | Default: "baseline" |
| current_age | INT | Computed from user_profile.birth_date |
| retirement_target_age | INT | From user_profile |
| years_to_retirement | INT | retirement_target_age − current_age |
| current_savings | DECIMAL(12,2) | Total investment account value at run time |
| annual_contribution | DECIMAL(12,2) | user_profile.savings_rate_target × annual_income |
| expected_return_pct | DECIMAL(5,4) | e.g. 0.07 for 7% |
| inflation_rate | DECIMAL(5,4) | e.g. 0.03 for 3% |
| projected_balance | DECIMAL(14,2) | Deterministic compound growth result |
| success_probability | DECIMAL(5,4) | From Monte Carlo (0.0–1.0) |
| monthly_retirement_income | DECIMAL(12,2) | projected_balance × 0.04 / 12 (4% rule) |
| is_current | BOOL | Only one baseline row should be true at a time |

---

### 19. `monte_carlo_results`

10,000-run simulation percentile distribution.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| projection_id | UUID | FK → retirement_projection |
| simulation_count | INT | Always 10,000 |
| percentile_10 | DECIMAL(14,2) | 10th percentile portfolio value |
| percentile_25 | DECIMAL(14,2) | |
| percentile_50 | DECIMAL(14,2) | Median outcome |
| percentile_75 | DECIMAL(14,2) | |
| percentile_90 | DECIMAL(14,2) | 90th percentile portfolio value |
| success_count | INT | Runs that didn't run out of money |
| failure_count | INT | simulation_count − success_count |
| computed_at | TIMESTAMP | |

> **Conditional skip**: if `current_savings` and `annual_contribution` are within 1% of the previous run, `monte_carlo_results` is not recomputed — the existing row is reused.

---

### 20. `scenario_results`

What-if analysis outputs from `RetirementAgent`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| scenario_name | VARCHAR | e.g. "Retire at 60" |
| scenario_type | VARCHAR | retire_early, increase_savings, reduce_spending, custom |
| parameters | JSONB | e.g. `{"retire_age": 60, "extra_savings": 500}` |
| projected_balance | DECIMAL(14,2) | |
| success_probability | DECIMAL(5,4) | |
| monthly_retirement_income | DECIMAL(12,2) | |
| compared_to_baseline | JSONB | Delta vs baseline: `{"balance_delta": -300000, "success_prob_delta": -0.06}` |
| computed_at | TIMESTAMP | |

---

### 21. `alerts`

Spending anomalies and financial alerts detected by `AlertAgent`.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| alert_type | VARCHAR | spending_spike, large_withdrawal, new_subscription, low_balance, unusual_merchant |
| severity | ENUM | low, medium, high |
| title | VARCHAR | Short alert headline |
| description | TEXT | Human-readable explanation |
| metadata | JSONB | e.g. `{"category": "dining", "amount": 340, "pct_increase": 210}` |
| is_read | BOOL | Default: false |
| is_dismissed | BOOL | Default: false |
| triggered_at | TIMESTAMP | |
| created_at | TIMESTAMP | |

**Index:** `(is_read, triggered_at)` — for unread alert feed queries.

---

### 22. `financial_insights`

LLM-generated insights with full audit trail.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| insight_type | VARCHAR | spending, savings, investment, retirement, general |
| category | VARCHAR | Nullable — specific category if insight is category-scoped |
| title | VARCHAR | Short headline |
| content | TEXT | Full LLM-generated prose |
| referenced_figures | JSONB | Numbers the LLM cited: `{"dining_total": 340.00, "savings_rate": 0.18}` |
| data_snapshot | JSONB | Raw analytics data passed to LLM — used to audit referenced_figures |
| is_verified | BOOL | Default: false. Set true by figure auditor if all referenced_figures match data_snapshot within 5% |
| model_used | VARCHAR | e.g. "qwen2.5:14b" |
| agent_name | VARCHAR | e.g. "insight_agent" |
| generated_at | TIMESTAMP | |
| valid_until | TIMESTAMP | Typically next day — stale insights filtered in API |

**Index:** `(generated_at, valid_until)`

> **is_verified=false** insights are shown in the frontend with a warning badge: "This insight could not be fully verified — review the numbers before acting."

---

### 23. `plaid_sync_log`

Audit log for every Plaid sync operation.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| sync_type | VARCHAR | accounts, transactions, balances, investments |
| status | ENUM | pending, success, failed |
| records_synced | INT | Default: 0 |
| cursor | VARCHAR | Plaid cursor state at time of log (for debugging) |
| error_message | TEXT | Populated on failure |
| started_at | TIMESTAMP | |
| completed_at | TIMESTAMP | |

---

### 24. `agent_run_log`

Complete execution log for every LangGraph agent run.

| Column | Type | Notes |
|---|---|---|
| id | UUID | Primary key |
| run_id | VARCHAR | LangGraph thread_id |
| agent_name | VARCHAR | orchestrator, categorization_agent, insight_agent, alert_agent, retirement_agent |
| trigger_type | VARCHAR | scheduled_daily, user_query, event |
| input | JSONB | State passed into agent |
| output | JSONB | Raw LLM response (for hallucination auditing) |
| status | VARCHAR | running, completed, failed, timeout |
| error_message | TEXT | |
| started_at | TIMESTAMP | |
| completed_at | TIMESTAMP | |
| duration_ms | INT | |

---

## Design Notes

### Why partition `transactions`?
The transactions table is the largest and most queried. Monthly range partitioning means analytics queries with date filters only touch relevant partitions — PostgreSQL prunes the rest automatically.

### Why `is_verified` on `financial_insights`?
LLMs can misread numbers even when given the correct data. The figure auditor in `validators.py` cross-checks every number the LLM cited (`referenced_figures`) against the actual values in `data_snapshot`. Any deviation >5% marks the insight unverified. This gives users a clear signal about insight reliability without hiding the content.

### Why `data_snapshot JSONB` on `financial_insights`?
Provides a complete audit trail: if a user questions an insight ("you said I spent $340 on dining but that's wrong"), you can compare exactly what data the LLM was given vs. what it claimed. Without this, debugging LLM outputs is guesswork.
