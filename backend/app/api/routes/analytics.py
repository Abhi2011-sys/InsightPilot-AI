"""Dataset-isolated deterministic analytics endpoints."""

import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.models import Dataset, DatasetSettings, SalesRecord
from app.schemas.analytics import (
    AnalyticsBreakdownsOut, AnalyticsDashboardOut, AnalyticsFilterOptionsOut,
    AnalyticsProductsOut, AnalyticsSummaryEndpointOut, AnalyticsTimeseriesOut,
    DatasetSettingsOut, DatasetSettingsUpdate,
)
from app.schemas.insights import InsightsResponseOut
from app.services.analytics import build_analytics, _parse_date
from app.services.insights import build_insights


router = APIRouter(prefix="/analytics", tags=["analytics"])


def _load_dataset(dataset_id: str, db: Session) -> tuple[Dataset, list[SalesRecord], DatasetSettings | None]:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    records = db.scalars(select(SalesRecord).where(SalesRecord.dataset_id == dataset_id)
                         .order_by(SalesRecord.row_number)).all()
    prefs = db.get(DatasetSettings, dataset_id)
    return dataset, records, prefs


@router.get("/{dataset_id}/dashboard", response_model=AnalyticsDashboardOut)
def dashboard_analytics(
    dataset_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    category: str | None = None,
    product: str | None = None,
    region: str | None = None,
    granularity: str = Query(default="monthly", pattern="^(daily|weekly|monthly)$"),
    include_duplicates: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    """Return all dashboard metrics under the same dataset and global filters."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date.")
    dataset, records, prefs = _load_dataset(dataset_id, db)
    return build_analytics(
        dataset, records, start_date=start_date, end_date=end_date,
        category=category, product=product, region=region,
        granularity=granularity, include_duplicates=include_duplicates,
        cost_basis_override=prefs.cost_basis if prefs else None,
    )


@router.get("/{dataset_id}/insights", response_model=InsightsResponseOut)
def dataset_insights(
    dataset_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    category: str | None = None,
    product: str | None = None,
    region: str | None = None,
    include_duplicates: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    """Return deterministic, explainable rules under dashboard-equivalent filters."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date.")
    dataset, records, prefs = _load_dataset(dataset_id, db)
    return build_insights(
        dataset, records, start_date=start_date, end_date=end_date,
        category=category, product=product, region=region,
        include_duplicates=include_duplicates,
        cost_basis_override=prefs.cost_basis if prefs else None,
        currency_code=prefs.currency_code if prefs else None,
    )


@router.get("/{dataset_id}/filters", response_model=AnalyticsFilterOptionsOut)
def analytics_filter_options(dataset_id: str, db: Session = Depends(get_db)) -> dict:
    """Return dimension options and the available date range for this dataset only."""
    dataset, records, _ = _load_dataset(dataset_id, db)
    mapping = json.loads(dataset.mapping_json or "{}")
    valid_records = []
    for record in records:
        try:
            issues = json.loads(record.row_errors_json or "[]")
        except (TypeError, json.JSONDecodeError):
            issues = []
        if not any(issue.get("severity", "error") == "error" for issue in issues):
            valid_records.append(record)
    dates = [parsed for row in valid_records if (parsed := _parse_date(row.order_date))]
    return {
        "dataset_id": dataset_id,
        "categories": sorted({row.product_category for row in valid_records if row.product_category}),
        "products": sorted({row.product_name for row in valid_records if row.product_name}),
        "regions": sorted({row.region for row in valid_records if row.region}),
        "min_date": min(dates) if dates else None,
        "max_date": max(dates) if dates else None,
        "record_count": dataset.record_count,
    }


@router.get("/{dataset_id}/settings", response_model=DatasetSettingsOut)
def get_dataset_settings(dataset_id: str, db: Session = Depends(get_db)) -> dict:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    settings = db.get(DatasetSettings, dataset_id)
    return {"dataset_id": dataset_id, "currency_code": settings.currency_code if settings else None,
            "cost_basis": settings.cost_basis if settings else None}


@router.patch("/{dataset_id}/settings", response_model=DatasetSettingsOut)
def update_dataset_settings(dataset_id: str, update: DatasetSettingsUpdate,
                           db: Session = Depends(get_db)) -> dict:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    settings = db.get(DatasetSettings, dataset_id)
    if settings is None:
        settings = DatasetSettings(dataset_id=dataset_id)
        db.add(settings)
    changes = update.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    return {"dataset_id": dataset_id, "currency_code": settings.currency_code,
            "cost_basis": settings.cost_basis}


@router.get("/{dataset_id}/summary", response_model=AnalyticsSummaryEndpointOut)
def analytics_summary_alias(dataset_id: str, start_date: date | None = None,
                            end_date: date | None = None, category: str | None = None,
                            product: str | None = None, region: str | None = None,
                            include_duplicates: bool = False,
                            db: Session = Depends(get_db)) -> dict:
    """Return KPI summary and same-duration previous-period comparisons."""
    result = dashboard_analytics(dataset_id, start_date, end_date, category, product, region,
                                 "monthly", include_duplicates, db)
    return {key: result[key] for key in ("dataset_id", "filters", "summary", "previous_period", "data_quality")}


@router.get("/{dataset_id}/timeseries", response_model=AnalyticsTimeseriesOut)
def analytics_timeseries(dataset_id: str, start_date: date | None = None,
                         end_date: date | None = None, category: str | None = None,
                         product: str | None = None, region: str | None = None,
                         granularity: str = Query(default="monthly", pattern="^(daily|weekly|monthly)$"),
                         include_duplicates: bool = False,
                         db: Session = Depends(get_db)) -> dict:
    result = dashboard_analytics(dataset_id, start_date, end_date, category, product, region,
                                 granularity, include_duplicates, db)
    return {"dataset_id": dataset_id, "filters": result["filters"], **result["timeseries"]}


@router.get("/{dataset_id}/breakdowns", response_model=AnalyticsBreakdownsOut)
def analytics_breakdowns(dataset_id: str, start_date: date | None = None,
                         end_date: date | None = None, category: str | None = None,
                         product: str | None = None, region: str | None = None,
                         include_duplicates: bool = False,
                         db: Session = Depends(get_db)) -> dict:
    result = dashboard_analytics(dataset_id, start_date, end_date, category, product, region,
                                 "monthly", include_duplicates, db)
    return {"dataset_id": dataset_id, "filters": result["filters"], **result["breakdowns"]}


@router.get("/{dataset_id}/products", response_model=AnalyticsProductsOut)
def analytics_products(dataset_id: str, start_date: date | None = None,
                       end_date: date | None = None, category: str | None = None,
                       product: str | None = None, region: str | None = None,
                       include_duplicates: bool = False,
                       sort_by: str = Query(default="revenue", pattern="^(revenue|profit)$"),
                       db: Session = Depends(get_db)) -> dict:
    result = dashboard_analytics(dataset_id, start_date, end_date, category, product, region,
                                 "monthly", include_duplicates, db)
    rows = result["breakdowns"]["product"]
    if sort_by == "profit":
        rows = sorted(rows, key=lambda row: (row["profit"] is not None, row["profit"] or 0), reverse=True)
    return {"dataset_id": dataset_id, "filters": result["filters"], "sort_by": sort_by,
            "top": rows[:10], "bottom": list(reversed(rows[-10:]))}
