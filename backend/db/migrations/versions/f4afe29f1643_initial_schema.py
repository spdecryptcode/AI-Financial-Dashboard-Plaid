"""initial schema

Revision ID: f4afe29f1643
Revises: 
Create Date: 2026-03-16 13:38:02.961935

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'f4afe29f1643'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- enums: create explicitly so op.create_table does not auto-emit CREATE TYPE ---
    bind = op.get_bind()
    postgresql.ENUM('checking', 'savings', 'credit', 'investment', 'loan', 'other',
                    name='account_type_enum').create(bind, checkfirst=True)
    postgresql.ENUM('debit', 'credit', 'transfer',
                    name='transaction_type_enum').create(bind, checkfirst=True)
    postgresql.ENUM('low', 'medium', 'high',
                    name='alert_severity_enum').create(bind, checkfirst=True)
    postgresql.ENUM('spending', 'investment', 'retirement', 'general',
                    name='insight_type_enum').create(bind, checkfirst=True)
    postgresql.ENUM('sandbox', 'development', 'production',
                    name='plaid_env_enum').create(bind, checkfirst=True)

    # --- user_profiles ---
    op.create_table(
        "user_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String, nullable=False, unique=True),
        sa.Column("display_name", sa.String),
        sa.Column("retirement_age_target", sa.Integer, default=65),
        sa.Column("monthly_income", sa.Numeric(14, 2)),
        sa.Column("risk_tolerance", sa.String),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()),
    )

    # --- plaid_connections ---
    op.create_table(
        "plaid_connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("institution_id", sa.String, nullable=False),
        sa.Column("institution_name", sa.String, nullable=False),
        sa.Column("access_token_enc", sa.LargeBinary, nullable=False),
        sa.Column("item_id", sa.String, nullable=False, unique=True),
        sa.Column("cursor", sa.String),
        sa.Column("env", postgresql.ENUM("sandbox", "development", "production", name="plaid_env_enum", create_type=False)),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_plaid_connections_user_id", "plaid_connections", ["user_id"])

    # --- accounts ---
    op.create_table(
        "accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plaid_connection_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plaid_connections.id", ondelete="SET NULL")),
        sa.Column("plaid_account_id", sa.String, unique=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("official_name", sa.String),
        sa.Column("type", postgresql.ENUM("checking", "savings", "credit", "investment", "loan", "other", name="account_type_enum", create_type=False)),
        sa.Column("subtype", sa.String),
        sa.Column("currency", sa.String(3), default="USD"),
        sa.Column("current_balance", sa.Numeric(14, 2)),
        sa.Column("available_balance", sa.Numeric(14, 2)),
        sa.Column("credit_limit", sa.Numeric(14, 2)),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_accounts_user_id", "accounts", ["user_id"])

    # --- transactions (partitioned) ---
    op.execute("""
        CREATE TABLE transactions (
            id          UUID NOT NULL DEFAULT gen_random_uuid(),
            account_id  UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            plaid_transaction_id TEXT,
            date        DATE NOT NULL,
            amount      NUMERIC(14,2) NOT NULL,
            currency    CHAR(3) NOT NULL DEFAULT 'USD',
            description TEXT NOT NULL,
            merchant_name TEXT,
            category    TEXT[],
            type        TEXT,
            pending     BOOLEAN NOT NULL DEFAULT FALSE,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (id, date)
        ) PARTITION BY RANGE (date)
    """)
    op.execute("CREATE INDEX ix_transactions_date_account ON transactions (date, account_id)")
    op.execute("CREATE INDEX ix_transactions_account_date ON transactions (account_id, date)")

    # Create initial monthly partitions (current year + next year)
    import datetime
    today = datetime.date.today()
    for year in (today.year, today.year + 1):
        for month in range(1, 13):
            start = f"{year}-{month:02d}-01"
            end_month = month + 1 if month < 12 else 1
            end_year = year if month < 12 else year + 1
            end = f"{end_year}-{end_month:02d}-01"
            part_name = f"transactions_{year}_{month:02d}"
            op.execute(
                f"CREATE TABLE {part_name} PARTITION OF transactions "
                f"FOR VALUES FROM ('{start}') TO ('{end}')"
            )

    # --- transactions_clean ---
    op.create_table(
        "transactions_clean",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("transaction_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("ai_category", sa.String, nullable=False),
        sa.Column("ai_subcategory", sa.String),
        sa.Column("normalized_merchant", sa.String),
        sa.Column("is_subscription", sa.Boolean, default=False),
        sa.Column("is_transfer", sa.Boolean, default=False),
        sa.Column("is_income", sa.Boolean, default=False),
        sa.Column("confidence", sa.Numeric(5, 4)),
        sa.Column("categorized_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_transactions_clean_ai_category", "transactions_clean", ["ai_category"])

    # --- subscriptions ---
    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("merchant_name", sa.String, nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("frequency", sa.String),
        sa.Column("first_seen", sa.Date),
        sa.Column("last_seen", sa.Date),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_subscriptions_user_id", "subscriptions", ["user_id"])

    # --- investments ---
    op.create_table(
        "investments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("security_id", sa.String),
        sa.Column("ticker_symbol", sa.String),
        sa.Column("security_name", sa.String),
        sa.Column("asset_class", sa.String),
        sa.Column("quantity", sa.Numeric(18, 8)),
        sa.Column("cost_basis", sa.Numeric(14, 2)),
        sa.Column("current_price", sa.Numeric(14, 4)),
        sa.Column("market_value", sa.Numeric(14, 2)),
        sa.Column("unrealized_gain_loss", sa.Numeric(14, 2)),
        sa.Column("price_as_of", sa.Date),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_investments_account_id", "investments", ["account_id"])

    # --- liabilities ---
    op.create_table(
        "liabilities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("liability_type", sa.String),
        sa.Column("original_principal", sa.Numeric(14, 2)),
        sa.Column("current_balance", sa.Numeric(14, 2)),
        sa.Column("interest_rate", sa.Numeric(7, 4)),
        sa.Column("minimum_payment", sa.Numeric(14, 2)),
        sa.Column("next_payment_due", sa.Date),
        sa.Column("maturity_date", sa.Date),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # --- net_worth_history ---
    op.create_table(
        "net_worth_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("total_assets", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_liabilities", sa.Numeric(14, 2), nullable=False),
        sa.Column("net_worth", sa.Numeric(14, 2), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "snapshot_date", name="uq_net_worth_user_date"),
    )
    op.create_index("ix_net_worth_history_user_date", "net_worth_history", ["user_id", "snapshot_date"])

    # --- asset_summary ---
    op.create_table(
        "asset_summary",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("cash", sa.Numeric(14, 2), default=0),
        sa.Column("investments", sa.Numeric(14, 2), default=0),
        sa.Column("real_estate", sa.Numeric(14, 2), default=0),
        sa.Column("other_assets", sa.Numeric(14, 2), default=0),
        sa.UniqueConstraint("user_id", "snapshot_date", name="uq_asset_summary_user_date"),
    )

    # --- liabilities_summary ---
    op.create_table(
        "liabilities_summary",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("credit_card_debt", sa.Numeric(14, 2), default=0),
        sa.Column("loans", sa.Numeric(14, 2), default=0),
        sa.Column("mortgage", sa.Numeric(14, 2), default=0),
        sa.Column("other_liabilities", sa.Numeric(14, 2), default=0),
        sa.UniqueConstraint("user_id", "snapshot_date", name="uq_liabilities_summary_user_date"),
    )

    # --- daily_spending ---
    op.create_table(
        "daily_spending",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False, default=0),
        sa.Column("transaction_count", sa.Integer, default=0),
        sa.UniqueConstraint("user_id", "date", name="uq_daily_spending_user_date"),
    )
    op.create_index("ix_daily_spending_user_date", "daily_spending", ["user_id", "date"])

    # --- monthly_spending ---
    op.create_table(
        "monthly_spending",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False, default=0),
        sa.Column("by_category", postgresql.JSON),
        sa.Column("calculated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "year", "month", name="uq_monthly_spending_user_ym"),
    )
    op.create_index("ix_monthly_spending_user_ym", "monthly_spending", ["user_id", "year", "month"])

    # --- category_trends ---
    op.create_table(
        "category_trends",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("category", sa.String, nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("transaction_count", sa.Integer),
        sa.Column("prev_month_amount", sa.Numeric(14, 2)),
        sa.Column("pct_change", sa.Numeric(7, 2)),
        sa.Column("trend_direction", sa.String),
        sa.UniqueConstraint("user_id", "year", "month", "category", name="uq_category_trends_user_ymc"),
    )

    # --- portfolio_positions ---
    op.create_table(
        "portfolio_positions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ticker_symbol", sa.String, nullable=False),
        sa.Column("security_name", sa.String),
        sa.Column("asset_class", sa.String),
        sa.Column("quantity", sa.Numeric(18, 8)),
        sa.Column("avg_cost_basis", sa.Numeric(14, 4)),
        sa.Column("current_price", sa.Numeric(14, 4)),
        sa.Column("market_value", sa.Numeric(14, 2)),
        sa.Column("unrealized_gain_loss", sa.Numeric(14, 2)),
        sa.Column("weight_pct", sa.Numeric(7, 4)),
        sa.Column("price_as_of", sa.Date),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "ticker_symbol", name="uq_portfolio_positions_user_ticker"),
    )

    # --- investment_history ---
    op.create_table(
        "investment_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("total_value", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_cost_basis", sa.Numeric(14, 2)),
        sa.Column("total_gain_loss", sa.Numeric(14, 2)),
        sa.UniqueConstraint("user_id", "snapshot_date", name="uq_investment_history_user_date"),
    )
    op.create_index("ix_investment_history_user_date", "investment_history", ["user_id", "snapshot_date"])

    # --- portfolio_allocations ---
    op.create_table(
        "portfolio_allocations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("asset_class", sa.String, nullable=False),
        sa.Column("actual_pct", sa.Numeric(7, 4)),
        sa.Column("target_pct", sa.Numeric(7, 4)),
        sa.Column("drift_pct", sa.Numeric(7, 4)),
        sa.Column("market_value", sa.Numeric(14, 2)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "asset_class", name="uq_portfolio_allocations_user_class"),
    )

    # --- retirement_projections ---
    op.create_table(
        "retirement_projections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("current_age", sa.Integer, nullable=False),
        sa.Column("retirement_age", sa.Integer, nullable=False),
        sa.Column("current_portfolio_value", sa.Numeric(14, 2), nullable=False),
        sa.Column("monthly_contribution", sa.Numeric(14, 2)),
        sa.Column("monthly_income_in_retirement", sa.Numeric(14, 2)),
        sa.Column("expected_return_rate", sa.Numeric(6, 4)),
        sa.Column("inflation_rate", sa.Numeric(6, 4), default=0.03),
        sa.Column("projected_at_retirement", sa.Numeric(14, 2)),
        sa.Column("years_until_retirement", sa.Integer),
        sa.Column("is_on_track", sa.Boolean),
        sa.Column("shortfall", sa.Numeric(14, 2)),
        sa.Column("calculated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_retirement_projections_user_id", "retirement_projections", ["user_id"])

    # --- monte_carlo_results ---
    op.create_table(
        "monte_carlo_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("projection_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("retirement_projections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("p10", sa.Numeric(16, 2)),
        sa.Column("p25", sa.Numeric(16, 2)),
        sa.Column("p50", sa.Numeric(16, 2)),
        sa.Column("p75", sa.Numeric(16, 2)),
        sa.Column("p90", sa.Numeric(16, 2)),
    )
    op.create_index("ix_monte_carlo_results_projection_year", "monte_carlo_results", ["projection_id", "year"])

    # --- scenario_results ---
    op.create_table(
        "scenario_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("monthly_contribution_delta", sa.Numeric(14, 2), default=0),
        sa.Column("retirement_age_delta", sa.Integer, default=0),
        sa.Column("expected_return_override", sa.Numeric(6, 4)),
        sa.Column("median_outcome", sa.Numeric(16, 2)),
        sa.Column("p10_outcome", sa.Numeric(16, 2)),
        sa.Column("p90_outcome", sa.Numeric(16, 2)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_scenario_results_user_id", "scenario_results", ["user_id"])

    # --- alerts ---
    op.create_table(
        "alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alert_type", sa.String, nullable=False),
        sa.Column("severity", postgresql.ENUM("low", "medium", "high", name="alert_severity_enum", create_type=False)),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("metadata", postgresql.JSON),
        sa.Column("is_read", sa.Boolean, default=False),
        sa.Column("is_dismissed", sa.Boolean, default=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_alerts_is_read_triggered_at", "alerts", ["is_read", "triggered_at"])

    # --- financial_insights ---
    op.create_table(
        "financial_insights",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("insight_type", postgresql.ENUM("spending", "investment", "retirement", "general", name="insight_type_enum", create_type=False)),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("referenced_figures", postgresql.JSON),
        sa.Column("data_snapshot", postgresql.JSON),
        sa.Column("is_verified", sa.Boolean, default=False),
        sa.Column("model_used", sa.String),
        sa.Column("run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_financial_insights_user_type", "financial_insights", ["user_id", "insight_type"])

    # --- plaid_sync_logs ---
    op.create_table(
        "plaid_sync_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("connection_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plaid_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String),
        sa.Column("added_count", sa.Integer, default=0),
        sa.Column("modified_count", sa.Integer, default=0),
        sa.Column("removed_count", sa.Integer, default=0),
        sa.Column("error_message", sa.Text),
    )
    op.create_index("ix_plaid_sync_logs_connection_id", "plaid_sync_logs", ["connection_id"])

    # --- agent_run_logs ---
    op.create_table(
        "agent_run_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE")),
        sa.Column("agent_name", sa.String, nullable=False),
        sa.Column("run_type", sa.String),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("error_message", sa.Text),
        sa.Column("thread_id", sa.String),
    )
    op.create_index("ix_agent_run_logs_user_agent", "agent_run_logs", ["user_id", "agent_name"])


def downgrade() -> None:
    op.drop_table("agent_run_logs")
    op.drop_table("plaid_sync_logs")
    op.drop_table("financial_insights")
    op.drop_table("alerts")
    op.drop_table("scenario_results")
    op.drop_table("monte_carlo_results")
    op.drop_table("retirement_projections")
    op.drop_table("portfolio_allocations")
    op.drop_table("investment_history")
    op.drop_table("portfolio_positions")
    op.drop_table("category_trends")
    op.drop_table("monthly_spending")
    op.drop_table("daily_spending")
    op.drop_table("liabilities_summary")
    op.drop_table("asset_summary")
    op.drop_table("net_worth_history")
    op.drop_table("liabilities")
    op.drop_table("investments")
    op.drop_table("subscriptions")
    op.drop_table("transactions_clean")
    # Drop partitions
    import datetime
    today = datetime.date.today()
    for year in (today.year, today.year + 1):
        for month in range(1, 13):
            op.execute(f"DROP TABLE IF EXISTS transactions_{year}_{month:02d}")
    op.drop_table("transactions")
    op.drop_table("accounts")
    op.drop_table("plaid_connections")
    op.drop_table("user_profiles")
    bind = op.get_bind()
    postgresql.ENUM(name='plaid_env_enum').drop(bind, checkfirst=True)
    postgresql.ENUM(name='insight_type_enum').drop(bind, checkfirst=True)
    postgresql.ENUM(name='alert_severity_enum').drop(bind, checkfirst=True)
    postgresql.ENUM(name='transaction_type_enum').drop(bind, checkfirst=True)
    postgresql.ENUM(name='account_type_enum').drop(bind, checkfirst=True)
