"""Typed analytics and per-dataset display preference contracts."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class DatasetSettingsUpdate(BaseModel):
    currency_code: str | None = Field(default=None, max_length=3)
    cost_basis: Literal["unit", "total"] | None = None

    @field_validator("currency_code")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        normalized = value.upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("Currency must be a three-letter ISO-style display code, such as INR.")
        return normalized


class DatasetSettingsOut(BaseModel):
    dataset_id: str
    currency_code: str | None = None
    cost_basis: Literal["unit", "total"] | None = None


class AnalyticsSummaryOut(BaseModel):
    total_revenue: float | None
    total_cost: float | None
    gross_profit: float | None
    profit_margin: float | None
    total_orders: int
    order_count_label: str
    units_sold: float | None
    average_order_value: float | None
    unique_customers: int | None
    unique_customers_explanation: str
    row_count: int
    excluded_invalid_rows: int
    excluded_duplicate_rows: int
    excluded_rows: int
    date_filtered_out_rows: int
    rows_missing_dates: int
    rows_missing_cost: int
    derived_revenue_rows: int
    profit_explanation: str
    revenue_explanation: str
    order_explanation: str
    margin_explanation: str


class AnalyticsDashboardOut(BaseModel):
    dataset_id: str
    filters: dict[str, Any]
    summary: AnalyticsSummaryOut
    previous_period: dict[str, Any] | None
    timeseries: dict[str, Any]
    breakdowns: dict[str, list[dict[str, Any]]]
    products: dict[str, list[dict[str, Any]]]
    data_quality: dict[str, int]
    cost_basis: str | None
    cost_basis_explanation: str


class AnalyticsSummaryEndpointOut(BaseModel):
    dataset_id: str
    filters: dict[str, Any]
    summary: AnalyticsSummaryOut
    previous_period: dict[str, Any] | None
    data_quality: dict[str, int]


class AnalyticsFilterOptionsOut(BaseModel):
    dataset_id: str
    categories: list[str]
    products: list[str]
    regions: list[str]
    min_date: date | None
    max_date: date | None
    record_count: int


class AnalyticsTimeseriesItemOut(BaseModel):
    period: str
    revenue: float | None
    cost: float | None
    profit: float | None
    orders: int
    quantity: float | None


class AnalyticsTimeseriesOut(BaseModel):
    dataset_id: str
    filters: dict[str, Any]
    granularity: Literal["daily", "weekly", "monthly"]
    items: list[AnalyticsTimeseriesItemOut]


class AnalyticsBreakdownItemOut(BaseModel):
    name: str
    revenue: float | None
    cost: float | None
    profit: float | None
    quantity: float | None
    orders: int
    contribution_percent: float | None


class AnalyticsBreakdownsOut(BaseModel):
    dataset_id: str
    filters: dict[str, Any]
    category: list[AnalyticsBreakdownItemOut]
    region: list[AnalyticsBreakdownItemOut]
    product: list[AnalyticsBreakdownItemOut]


class AnalyticsProductsOut(BaseModel):
    dataset_id: str
    filters: dict[str, Any]
    sort_by: Literal["revenue", "profit"]
    top: list[AnalyticsBreakdownItemOut]
    bottom: list[AnalyticsBreakdownItemOut]
