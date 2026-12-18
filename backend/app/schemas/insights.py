"""Typed response contracts for deterministic business insights."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class InsightMetricOut(BaseModel):
    key: str
    label: str
    current_value: Decimal | int | None
    previous_value: Decimal | int | None = None
    change: Decimal | int | None = None
    change_percent: Decimal | None = None
    unit: Literal["currency", "percent", "percentage_points", "count", "units", "share"]
    change_unit: Literal["currency", "percent", "percentage_points", "count", "units", "share"] | None = None
    observation_count: int = Field(ge=0)


class InsightComparisonPeriodOut(BaseModel):
    current_start: date
    current_end: date
    previous_start: date
    previous_end: date


class InsightTriggerOut(BaseModel):
    threshold: Decimal | int
    operator: Literal[">", ">=", "<", "<=", "change_percent<=", "change_percent>=", "abs(change_percent)>=", "change_pp<="]
    observed_value: Decimal | int
    summary: str


class BusinessInsightOut(BaseModel):
    insight_id: str
    rule_id: str
    title: str
    category: Literal["revenue", "profitability", "product", "concentration", "category", "regional", "customer_value", "data_quality"]
    severity: Literal["info", "opportunity", "warning", "high"]
    supporting_metrics: list[InsightMetricOut]
    comparison_period: InsightComparisonPeriodOut | None
    observation_count: int = Field(ge=0)
    triggering_rule: InsightTriggerOut
    explanation: str
    recommended_action: str
    data_limitations: list[str]


class InsightSuppressionOut(BaseModel):
    rule_id: str
    reason: str


class InsightsResponseOut(BaseModel):
    dataset_id: str
    currency_code: str | None
    applied_filters: dict[str, Any]
    data_exclusions: dict[str, int]
    insight_counts: dict[str, int]
    suppression_reasons: list[InsightSuppressionOut]
    insights: list[BusinessInsightOut]
