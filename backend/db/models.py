"""SQLAlchemy ORM models — mapped exactly to the DB schema created by migration.

Partitioning note:
  The `transactions` table uses PostgreSQL PARTITION BY RANGE(date).
  Child partitions are created in the initial migration.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    ARRAY,
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from db.base import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


# ─────────────────────────────────────────────────────────────────────────────
# 1. user_profiles
# ─────────────────────────────────────────────────────────────────────────────
class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String)
    retirement_age_target: Mapped[Optional[int]] = mapped_column(Integer)
    monthly_income: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    risk_tolerance: Mapped[Optional[str]] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. plaid_connections
# ─────────────────────────────────────────────────────────────────────────────
class PlaidConnection(Base):
    __tablename__ = "plaid_connections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    institution_id: Mapped[str] = mapped_column(String, nullable=False)
    institution_name: Mapped[str] = mapped_column(String, nullable=False)
    # AES-256 encrypted at rest — bytea column
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    item_id: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    cursor: Mapped[Optional[str]] = mapped_column(String)
    env: Mapped[Optional[str]] = mapped_column(ENUM("sandbox", "development", "production", name="plaid_env_enum", create_type=False))
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_plaid_connections_user_id", "user_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 3. accounts
# ─────────────────────────────────────────────────────────────────────────────
class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    plaid_connection_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plaid_connections.id", ondelete="SET NULL")
    )
    plaid_account_id: Mapped[Optional[str]] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    official_name: Mapped[Optional[str]] = mapped_column(String)
    type: Mapped[Optional[str]] = mapped_column(ENUM("checking", "savings", "credit", "investment", "loan", "other", "depository", "brokerage", name="account_type_enum", create_type=False))
    subtype: Mapped[Optional[str]] = mapped_column(String)
    currency: Mapped[Optional[str]] = mapped_column(String(3))
    current_balance: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    available_balance: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    credit_limit: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    transactions: Mapped[list["Transaction"]] = relationship("Transaction", back_populates="account")
    investments: Mapped[list["Investment"]] = relationship("Investment", back_populates="account")
    liabilities: Mapped[list["Liability"]] = relationship("Liability", back_populates="account")

    __table_args__ = (Index("ix_accounts_user_id", "user_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 4. transactions  (partitioned by date)
# ─────────────────────────────────────────────────────────────────────────────
class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    plaid_transaction_id: Mapped[Optional[str]] = mapped_column(Text)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    merchant_name: Mapped[Optional[str]] = mapped_column(Text)
    category: Mapped[Optional[list]] = mapped_column(ARRAY(Text))
    type: Mapped[Optional[str]] = mapped_column(Text)
    pending: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    account: Mapped["Account"] = relationship("Account", back_populates="transactions")
    # Relationship omitted: transactions is partitioned — explicit joins used in queries

    __table_args__ = (
        Index("ix_transactions_account_date", "account_id", "date"),
        Index("ix_transactions_date_account", "date", "account_id"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 5. transactions_clean
# ─────────────────────────────────────────────────────────────────────────────
class TransactionClean(Base):
    __tablename__ = "transactions_clean"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), unique=True, nullable=False
    )
    ai_category: Mapped[str] = mapped_column(String, nullable=False)
    ai_subcategory: Mapped[Optional[str]] = mapped_column(String)
    normalized_merchant: Mapped[Optional[str]] = mapped_column(String)
    is_subscription: Mapped[Optional[bool]] = mapped_column(Boolean)
    is_transfer: Mapped[Optional[bool]] = mapped_column(Boolean)
    is_income: Mapped[Optional[bool]] = mapped_column(Boolean)
    confidence: Mapped[Optional[float]] = mapped_column(Numeric(5, 4))
    categorized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # No back_populates — Transaction.clean relationship removed (partitioned table)

    __table_args__ = (Index("ix_transactions_clean_ai_category", "ai_category"),)


# ─────────────────────────────────────────────────────────────────────────────
# 6. subscriptions
# ─────────────────────────────────────────────────────────────────────────────
class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    merchant_name: Mapped[str] = mapped_column(String, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    frequency: Mapped[Optional[str]] = mapped_column(String)
    first_seen: Mapped[Optional[date]] = mapped_column(Date)
    last_seen: Mapped[Optional[date]] = mapped_column(Date)
    is_active: Mapped[Optional[bool]] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_subscriptions_user_id", "user_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 7. investments
# ─────────────────────────────────────────────────────────────────────────────
class Investment(Base):
    __tablename__ = "investments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    security_id: Mapped[Optional[str]] = mapped_column(String)
    ticker_symbol: Mapped[Optional[str]] = mapped_column(String)
    security_name: Mapped[Optional[str]] = mapped_column(String)
    asset_class: Mapped[Optional[str]] = mapped_column(String)
    quantity: Mapped[Optional[float]] = mapped_column(Numeric(18, 8))
    cost_basis: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    current_price: Mapped[Optional[float]] = mapped_column(Numeric(14, 4))
    market_value: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    unrealized_gain_loss: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    price_as_of: Mapped[Optional[date]] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    account: Mapped["Account"] = relationship("Account", back_populates="investments")

    __table_args__ = (
        Index("ix_investments_account_id", "account_id"),
        UniqueConstraint("account_id", "security_id", name="uq_investments_account_security"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 8. liabilities
# ─────────────────────────────────────────────────────────────────────────────
class Liability(Base):
    __tablename__ = "liabilities"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    liability_type: Mapped[Optional[str]] = mapped_column(String)
    original_principal: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    current_balance: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    interest_rate: Mapped[Optional[float]] = mapped_column(Numeric(7, 4))
    minimum_payment: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    next_payment_due: Mapped[Optional[date]] = mapped_column(Date)
    maturity_date: Mapped[Optional[date]] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    account: Mapped["Account"] = relationship("Account", back_populates="liabilities")


# ─────────────────────────────────────────────────────────────────────────────
# 9. net_worth_history
# ─────────────────────────────────────────────────────────────────────────────
class NetWorthHistory(Base):
    __tablename__ = "net_worth_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_assets: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    total_liabilities: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    net_worth: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "snapshot_date", name="uq_net_worth_user_date"),
        Index("ix_net_worth_history_user_date", "user_id", "snapshot_date"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 10. asset_summary
# ─────────────────────────────────────────────────────────────────────────────
class AssetSummary(Base):
    __tablename__ = "asset_summary"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    cash: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    investments: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    real_estate: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    other_assets: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))

    __table_args__ = (
        UniqueConstraint("user_id", "snapshot_date", name="uq_asset_summary_user_date"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 11. liabilities_summary
# ─────────────────────────────────────────────────────────────────────────────
class LiabilitySummary(Base):
    __tablename__ = "liabilities_summary"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    credit_card_debt: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    loans: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    mortgage: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    other_liabilities: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))

    __table_args__ = (
        UniqueConstraint("user_id", "snapshot_date", name="uq_liabilities_summary_user_date"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 12. daily_spending
# ─────────────────────────────────────────────────────────────────────────────
class DailySpending(Base):
    __tablename__ = "daily_spending"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    transaction_count: Mapped[Optional[int]] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_daily_spending_user_date"),
        Index("ix_daily_spending_user_date", "user_id", "date"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 13. monthly_spending
# ─────────────────────────────────────────────────────────────────────────────
class MonthlySpending(Base):
    __tablename__ = "monthly_spending"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    by_category: Mapped[Optional[dict]] = mapped_column(JSON)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "year", "month", name="uq_monthly_spending_user_ym"),
        Index("ix_monthly_spending_user_ym", "user_id", "year", "month"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 14. category_trends
# ─────────────────────────────────────────────────────────────────────────────
class CategoryTrend(Base):
    __tablename__ = "category_trends"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    transaction_count: Mapped[Optional[int]] = mapped_column(Integer)
    prev_month_amount: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    pct_change: Mapped[Optional[float]] = mapped_column(Numeric(7, 2))
    trend_direction: Mapped[Optional[str]] = mapped_column(String)

    __table_args__ = (
        UniqueConstraint("user_id", "year", "month", "category", name="uq_category_trends_user_ymc"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 15. portfolio_positions
# ─────────────────────────────────────────────────────────────────────────────
class PortfolioPosition(Base):
    __tablename__ = "portfolio_positions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    ticker_symbol: Mapped[str] = mapped_column(String, nullable=False)
    security_name: Mapped[Optional[str]] = mapped_column(String)
    asset_class: Mapped[Optional[str]] = mapped_column(String)
    quantity: Mapped[Optional[float]] = mapped_column(Numeric(18, 8))
    avg_cost_basis: Mapped[Optional[float]] = mapped_column(Numeric(14, 4))
    current_price: Mapped[Optional[float]] = mapped_column(Numeric(14, 4))
    market_value: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    unrealized_gain_loss: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    weight_pct: Mapped[Optional[float]] = mapped_column(Numeric(7, 4))
    price_as_of: Mapped[Optional[date]] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "ticker_symbol", name="uq_portfolio_positions_user_ticker"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 16. investment_history
# ─────────────────────────────────────────────────────────────────────────────
class InvestmentHistory(Base):
    __tablename__ = "investment_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_value: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    total_cost_basis: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    total_gain_loss: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))

    __table_args__ = (
        UniqueConstraint("user_id", "snapshot_date", name="uq_investment_history_user_date"),
        Index("ix_investment_history_user_date", "user_id", "snapshot_date"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 17. portfolio_allocations
# ─────────────────────────────────────────────────────────────────────────────
class PortfolioAllocation(Base):
    __tablename__ = "portfolio_allocations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    asset_class: Mapped[str] = mapped_column(String, nullable=False)
    actual_pct: Mapped[Optional[float]] = mapped_column(Numeric(7, 4))
    target_pct: Mapped[Optional[float]] = mapped_column(Numeric(7, 4))
    drift_pct: Mapped[Optional[float]] = mapped_column(Numeric(7, 4))
    market_value: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "asset_class", name="uq_portfolio_allocations_user_class"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 18. retirement_projections
# ─────────────────────────────────────────────────────────────────────────────
class RetirementProjection(Base):
    __tablename__ = "retirement_projections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    current_age: Mapped[int] = mapped_column(Integer, nullable=False)
    retirement_age: Mapped[int] = mapped_column(Integer, nullable=False)
    current_portfolio_value: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    monthly_contribution: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    monthly_income_in_retirement: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    expected_return_rate: Mapped[Optional[float]] = mapped_column(Numeric(6, 4))
    inflation_rate: Mapped[Optional[float]] = mapped_column(Numeric(6, 4))
    projected_at_retirement: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    years_until_retirement: Mapped[Optional[int]] = mapped_column(Integer)
    is_on_track: Mapped[Optional[bool]] = mapped_column(Boolean)
    shortfall: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    monte_carlo: Mapped[list["MonteCarloResult"]] = relationship(
        "MonteCarloResult", back_populates="projection"
    )

    __table_args__ = (Index("ix_retirement_projections_user_id", "user_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 19. monte_carlo_results
# ─────────────────────────────────────────────────────────────────────────────
class MonteCarloResult(Base):
    __tablename__ = "monte_carlo_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    projection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("retirement_projections.id", ondelete="CASCADE"), nullable=False
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    p10: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p25: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p50: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p75: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p90: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))

    projection: Mapped["RetirementProjection"] = relationship(
        "RetirementProjection", back_populates="monte_carlo"
    )

    __table_args__ = (Index("ix_monte_carlo_results_projection_year", "projection_id", "year"),)


# ─────────────────────────────────────────────────────────────────────────────
# 20. scenario_results
# ─────────────────────────────────────────────────────────────────────────────
class ScenarioResult(Base):
    __tablename__ = "scenario_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    monthly_contribution_delta: Mapped[Optional[float]] = mapped_column(Numeric(14, 2))
    retirement_age_delta: Mapped[Optional[int]] = mapped_column(Integer)
    expected_return_override: Mapped[Optional[float]] = mapped_column(Numeric(6, 4))
    median_outcome: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p10_outcome: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    p90_outcome: Mapped[Optional[float]] = mapped_column(Numeric(16, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_scenario_results_user_id", "user_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 21. alerts
# ─────────────────────────────────────────────────────────────────────────────
class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(String, nullable=False)
    severity: Mapped[Optional[str]] = mapped_column(ENUM("low", "medium", "high", name="alert_severity_enum", create_type=False))
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    meta: Mapped[Optional[dict]] = mapped_column("metadata", JSON)
    is_read: Mapped[Optional[bool]] = mapped_column(Boolean)
    is_dismissed: Mapped[Optional[bool]] = mapped_column(Boolean)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_alerts_is_read_triggered_at", "is_read", "triggered_at"),)


# ─────────────────────────────────────────────────────────────────────────────
# 22. financial_insights
# ─────────────────────────────────────────────────────────────────────────────
class FinancialInsight(Base):
    __tablename__ = "financial_insights"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    insight_type: Mapped[Optional[str]] = mapped_column(ENUM("spending", "investment", "retirement", "general", name="insight_type_enum", create_type=False))
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    referenced_figures: Mapped[Optional[dict]] = mapped_column(JSON)
    data_snapshot: Mapped[Optional[dict]] = mapped_column(JSON)
    is_verified: Mapped[Optional[bool]] = mapped_column(Boolean)
    model_used: Mapped[Optional[str]] = mapped_column(String)
    run_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_financial_insights_user_type", "user_id", "insight_type"),)


# ─────────────────────────────────────────────────────────────────────────────
# 23. plaid_sync_logs
# ─────────────────────────────────────────────────────────────────────────────
class PlaidSyncLog(Base):
    __tablename__ = "plaid_sync_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plaid_connections.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    status: Mapped[Optional[str]] = mapped_column(String)
    added_count: Mapped[Optional[int]] = mapped_column(Integer)
    modified_count: Mapped[Optional[int]] = mapped_column(Integer)
    removed_count: Mapped[Optional[int]] = mapped_column(Integer)
    error_message: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (Index("ix_plaid_sync_logs_connection_id", "connection_id"),)


# ─────────────────────────────────────────────────────────────────────────────
# 24. agent_run_logs
# ─────────────────────────────────────────────────────────────────────────────
class AgentRunLog(Base):
    __tablename__ = "agent_run_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE")
    )
    agent_name: Mapped[str] = mapped_column(String, nullable=False)
    run_type: Mapped[Optional[str]] = mapped_column(String)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    status: Mapped[Optional[str]] = mapped_column(String)
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    thread_id: Mapped[Optional[str]] = mapped_column(String)

    __table_args__ = (Index("ix_agent_run_logs_user_agent", "user_id", "agent_name"),)
