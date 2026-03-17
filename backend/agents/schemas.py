"""
Shared Pydantic schemas for structured agent outputs.
All agents return one of these validated objects.
"""
from __future__ import annotations
from typing import Optional, Any
from pydantic import BaseModel, Field


class CategoryResult(BaseModel):
    category: str
    subcategory: Optional[str] = None
    normalized_merchant: Optional[str] = None
    is_subscription: bool = False
    is_transfer: bool = False
    is_income: bool = False
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)


class InsightResult(BaseModel):
    insight_type: str  # spending | investment | retirement | general
    title: str
    body: str
    referenced_figures: dict[str, Any] = Field(default_factory=dict)
    is_verified: bool = False


class AlertResult(BaseModel):
    alert_type: str
    severity: str  # low | medium | high
    title: str
    message: str
    should_fire: bool = True


class RetirementInsight(BaseModel):
    is_on_track: bool
    projected_value: float
    corpus_needed: float
    shortfall: float
    recommendation: str


class OrchestratorDecision(BaseModel):
    next_agent: str  # "categorization" | "insight" | "alert" | "retirement" | "END"
    reasoning: str
