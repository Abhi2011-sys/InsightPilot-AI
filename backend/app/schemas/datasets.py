"""Dataset import and retrieval response models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ValidationIssueOut(BaseModel):
    code: str
    message: str
    column: str | None = None
    rows: list[int] = Field(default_factory=list)
    severity: str = "error"
    count: int = 1


class QualitySummaryOut(BaseModel):
    error_count: int
    warning_count: int
    issue_count: int
    valid_rows: int
    rejected_rows: int
    missing_value_count: int
    duplicate_rows: int


class DatasetOut(BaseModel):
    id: str
    filename: str
    uploaded_at: datetime
    record_count: int
    validation_status: str
    mapping: dict[str, str | None]
    validation_summary: list[ValidationIssueOut]
    quality_summary: QualitySummaryOut


class RecordOut(BaseModel):
    id: int
    dataset_id: str
    row_number: int
    order_id: str | None = None
    order_date: str | None = None
    product_name: str | None = None
    product_category: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    revenue: float | None = None
    unit_cost: float | None = None
    discount: float | None = None
    customer_id: str | None = None
    region: str | None = None
    sales_channel: str | None = None
    raw_data: dict[str, Any]
    row_errors: list[dict[str, Any]]


class DatasetListOut(BaseModel):
    items: list[DatasetOut]


class DatasetRecordsOut(BaseModel):
    dataset_id: str
    total: int
    offset: int
    limit: int
    items: list[RecordOut]


class CsvPreviewOut(BaseModel):
    filename: str
    columns: list[str]
    mapping: dict[str, str | None]
    required_fields: list[str]
    row_count: int
    delimiter: str
    encoding: str
    summary: QualitySummaryOut
    issues: list[ValidationIssueOut]
    preview: list[dict[str, str]]


class ImportSettingsOut(BaseModel):
    max_file_size_mb: int
