"""Deterministic, dataset-scoped calculations over normalized sales rows."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any

from app.core.models import Dataset, SalesRecord
from app.core.data_quality import parse_decimal


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _as_number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        # ISO dates and imported ISO datetimes are normalized by the import layer.
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def _basis(mapping: dict[str, str | None], override: str | None) -> tuple[str | None, str]:
    if override in {"unit", "total"}:
        return override, f"Cost basis explicitly set to {override} cost in dataset settings."
    source = (mapping.get("unit_cost") or "").casefold()
    if re.search(r"\b(unit|per item|per unit|each)\b", source):
        return "unit", f"'{mapping['unit_cost']}' identifies a per-unit cost; multiplied by quantity."
    if re.search(r"\b(total|line|extended|order)\b", source):
        return "total", f"'{mapping['unit_cost']}' identifies a line or total cost; used as stored."
    if source:
        return None, f"The mapped cost column '{mapping['unit_cost']}' has ambiguous basis. Set it in dataset settings."
    return None, "No cost column is mapped; cost, profit, and margin are unavailable."


def _row_error_flags(record: SalesRecord) -> tuple[bool, bool]:
    try:
        issues = json.loads(record.row_errors_json or "[]")
    except (TypeError, json.JSONDecodeError):
        issues = []
    invalid = any(issue.get("severity", "error") == "error" for issue in issues)
    duplicate = any(issue.get("code") == "duplicate_record" for issue in issues)
    return invalid, duplicate


def _line(record: SalesRecord, mapping: dict[str, str | None], basis: str | None) -> dict[str, Any]:
    try:
        source_row = json.loads(record.raw_data_json or "{}")
    except (TypeError, json.JSONDecodeError):
        source_row = {}

    def numeric(field: str, normalized: Any) -> Decimal | None:
        column = mapping.get(field)
        source_value = source_row.get(column) if column else None
        if source_value is not None and str(source_value).strip():
            # The original source cell is authoritative; normalized SQLite
            # Float fields remain available as a compatibility fallback.
            exact = parse_decimal(source_value)
            if exact is not None:
                return exact
        return _decimal(normalized)

    quantity = numeric("quantity", record.quantity)
    unit_price = numeric("unit_price", record.unit_price)
    source_revenue = numeric("revenue", record.revenue) if mapping.get("revenue") else None
    revenue = source_revenue
    revenue_source = "source"
    if revenue is None and mapping.get("quantity") and mapping.get("unit_price") and quantity is not None and unit_price is not None:
        revenue = quantity * unit_price
        revenue_source = "quantity × unit price"
    cost_value = numeric("unit_cost", record.unit_cost) if mapping.get("unit_cost") else None
    if cost_value is None or basis is None:
        cost = None
    elif basis == "unit" and quantity is not None:
        cost = cost_value * quantity
    else:
        cost = cost_value
    return {
        "record": record,
        "date": _parse_date(record.order_date),
        "quantity": quantity,
        "revenue": revenue,
        "revenue_source": revenue_source,
        "cost": cost,
        "profit": revenue - cost if revenue is not None and cost is not None else None,
    }


def _sum(values: list[Decimal | None], complete: bool = False) -> Decimal | None:
    if not values:
        return Decimal("0")
    known = [value for value in values if value is not None]
    if complete and len(known) != len(values):
        return None
    return sum(known, Decimal("0"))


def _aggregate(lines: list[dict[str, Any]], dataset: Dataset, mapping: dict[str, str | None], basis: str | None,
               basis_explanation: str, include_duplicates: bool, period: tuple[date, date] | None = None) -> dict:
    dates = [line["date"] for line in lines if line["date"]]
    start, end = period or (min(dates), max(dates)) if dates else (None, None)
    selected: list[dict[str, Any]] = []
    excluded_invalid = excluded_duplicates = date_excluded = 0
    for line in lines:
        record = line["record"]
        invalid, duplicate = _row_error_flags(record)
        if invalid:
            excluded_invalid += 1
            continue
        if duplicate and not include_duplicates:
            excluded_duplicates += 1
            continue
        row_date = line["date"]
        if start and (row_date is None or row_date < start):
            date_excluded += 1
            continue
        if end and (row_date is None or row_date > end):
            date_excluded += 1
            continue
        selected.append(line)

    revenue = _sum([line["revenue"] for line in selected])
    cost = _sum([line["cost"] for line in selected], complete=True) if basis and selected else None
    profit = revenue - cost if selected and revenue is not None and cost is not None else None
    profit_margin = profit / revenue if profit is not None and revenue not in (None, 0) else None
    orders = {record.order_id for line in selected if (record := line["record"]).order_id} if mapping.get("order_id") else set()
    order_count = len(orders) if orders else len(selected)
    order_label = "distinct orders" if orders else (
        "record count (no non-empty order IDs)" if mapping.get("order_id") else
        "record count (order ID unavailable)"
    )
    units = _sum([line["quantity"] for line in selected], complete=True) if mapping.get("quantity") else None
    customers = ({record.customer_id for line in selected if (record := line["record"]).customer_id}
                 if mapping.get("customer_id") else None)
    aov = revenue / order_count if revenue is not None and order_count > 0 else None
    missing_cost = sum(line["cost"] is None for line in selected)
    missing_date = sum(line["date"] is None for line in selected)
    derived_revenue_rows = sum(line["revenue_source"] != "source" for line in selected if line["revenue"] is not None)
    return {
        "total_revenue": _as_number(revenue),
        "total_cost": _as_number(cost),
        "gross_profit": _as_number(profit),
        "profit_margin": _as_number(profit_margin),
        "total_orders": order_count,
        "order_count_label": order_label,
        "units_sold": _as_number(units),
        "average_order_value": _as_number(aov),
        "unique_customers": len(customers) if customers else None,
        "unique_customers_explanation": "Distinct non-empty customer IDs." if customers else (
            "No non-empty customer IDs are available in the included rows." if mapping.get("customer_id") else
            "Customer ID is not mapped for this dataset."
        ),
        "row_count": len(selected),
        "excluded_invalid_rows": excluded_invalid,
        "excluded_duplicate_rows": excluded_duplicates,
        "excluded_rows": excluded_invalid + excluded_duplicates,
        "date_filtered_out_rows": date_excluded,
        "rows_missing_dates": missing_date,
        "rows_missing_cost": missing_cost,
        "derived_revenue_rows": derived_revenue_rows,
        "profit_explanation": basis_explanation if basis is None else (
            f"Gross profit = revenue − cost. {basis_explanation}" if cost is not None else
            "No valid rows are included in this selection; cost and profit are unavailable." if not selected else
            f"Cost is incomplete for {missing_cost} included row(s); profit is withheld rather than treating missing cost as zero."
        ),
        "revenue_explanation": "Source revenue is preferred; when absent, quantity × unit price is used without modifying the stored source field.",
        "order_explanation": "Counts distinct non-empty order IDs; repeated IDs are valid line items." if orders else
                            "No usable order IDs are available; this is a record count, not a distinct-order count.",
        "margin_explanation": "Total gross profit divided by total revenue; undefined when revenue is zero or unavailable.",
        # Private, Decimal-preserving values for backend consumers such as the
        # deterministic insight engine. Public response models omit this key.
        "_decimal_metrics": {
            "total_revenue": revenue, "total_cost": cost, "gross_profit": profit,
            "profit_margin": profit_margin, "units_sold": units, "average_order_value": aov,
        },
        "_selected_lines": selected,
    }


@dataclass(frozen=True)
class AnalyticsSnapshot:
    """Internal financial snapshot shared by dashboard and insight calculations."""

    dataset_id: str
    mapping: dict[str, str | None]
    cost_basis: str | None
    cost_basis_explanation: str
    filters: dict[str, Any]
    filtered_lines: list[dict[str, Any]]
    date_filter_applied: bool
    current_period: tuple[date, date] | None
    previous_period: tuple[date, date] | None
    current: dict[str, Any]
    comparison_current: dict[str, Any]
    previous: dict[str, Any] | None
    current_groups: dict[str, dict[str, dict[str, Any]]]
    previous_groups: dict[str, dict[str, dict[str, Any]]]


def build_analytics_snapshot(dataset: Dataset, records: list[SalesRecord], *,
                             start_date: date | None = None, end_date: date | None = None,
                             category: str | None = None, product: str | None = None,
                             region: str | None = None, include_duplicates: bool = False,
                             cost_basis_override: str | None = None,
                             include_dimension_groups: bool = True) -> AnalyticsSnapshot:
    """Build filtered current/prior aggregates while retaining Decimal precision."""
    mapping = json.loads(dataset.mapping_json or "{}")
    basis, basis_explanation = _basis(mapping, cost_basis_override)
    lines = _filter_lines([_line(record, mapping, basis) for record in records],
                          category=category, product=product, region=region)
    dates = [line["date"] for line in lines if line["date"]]
    actual_start = start_date or (min(dates) if dates else None)
    actual_end = end_date or (max(dates) if dates else None)
    if actual_start and actual_end and actual_start > actual_end:
        if start_date and not end_date:
            actual_end = actual_start
        elif end_date and not start_date:
            actual_start = actual_end
    current_period = (actual_start, actual_end) if actual_start and actual_end else None
    # Dashboard KPIs without date filters include undated rows. Insights need a
    # comparable, date-bounded period, so the same current aggregate is retained.
    metric_period = (start_date or date.min, end_date or date.max) if start_date or end_date else None
    current = _aggregate(lines, dataset, mapping, basis, basis_explanation,
                         include_duplicates, metric_period)
    comparison_current = _aggregate(lines, dataset, mapping, basis, basis_explanation,
                                    include_duplicates, current_period) if current_period else current
    previous_period = None
    previous = None
    if current_period:
        days = (current_period[1] - current_period[0]).days + 1
        previous_period = (current_period[0] - timedelta(days=days), current_period[0] - timedelta(days=1))
        previous = _aggregate(lines, dataset, mapping, basis, basis_explanation,
                              include_duplicates, previous_period)

    def groups_for(period: tuple[date, date] | None) -> dict[str, dict[str, dict[str, Any]]]:
        result: dict[str, dict[str, dict[str, Any]]] = {"product": {}, "category": {}, "region": {}}
        accessors = {
            "product": lambda r: r.product_name,
            "category": lambda r: r.product_category,
            "region": lambda r: r.region,
        }
        eligible: dict[str, dict[str, list[dict[str, Any]]]] = {key: defaultdict(list) for key in result}
        for line in lines:
            invalid, duplicate = _row_error_flags(line["record"])
            if invalid or (duplicate and not include_duplicates):
                continue
            if period and (line["date"] is None or not period[0] <= line["date"] <= period[1]):
                continue
            for dimension, accessor in accessors.items():
                name = accessor(line["record"])
                if name:
                    eligible[dimension][name].append(line)
        for dimension, groups in eligible.items():
            result[dimension] = {
                name: _aggregate(group, dataset, mapping, basis, basis_explanation,
                                 include_duplicates)
                for name, group in groups.items()
            }
        return result

    return AnalyticsSnapshot(
        dataset_id=dataset.id, mapping=mapping, cost_basis=basis,
        cost_basis_explanation=basis_explanation,
        filters={"start_date": actual_start, "end_date": actual_end, "category": category,
                 "product": product, "region": region, "include_duplicates": include_duplicates},
        filtered_lines=lines, date_filter_applied=bool(start_date or end_date),
        current_period=current_period, previous_period=previous_period,
        current=current, comparison_current=comparison_current, previous=previous,
        current_groups=groups_for(current_period) if include_dimension_groups else {},
        previous_groups=groups_for(previous_period) if include_dimension_groups else {},
    )


def _filter_lines(lines: list[dict[str, Any]], *, category: str | None, product: str | None,
                  region: str | None) -> list[dict[str, Any]]:
    result = []
    for line in lines:
        record = line["record"]
        if category and (record.product_category or "").casefold() != category.casefold():
            continue
        if product and (record.product_name or "").casefold() != product.casefold():
            continue
        if region and (record.region or "").casefold() != region.casefold():
            continue
        result.append(line)
    return result


def build_analytics(dataset: Dataset, records: list[SalesRecord], *, start_date: date | None = None,
                    end_date: date | None = None, category: str | None = None, product: str | None = None,
                    region: str | None = None, granularity: str = "monthly", include_duplicates: bool = False,
                    cost_basis_override: str | None = None) -> dict:
    """Build KPI, previous-period, trend, breakdown and product results for filters."""
    snapshot = build_analytics_snapshot(
        dataset, records, start_date=start_date, end_date=end_date,
        category=category, product=product, region=region,
        include_duplicates=include_duplicates, cost_basis_override=cost_basis_override,
        include_dimension_groups=False,
    )
    mapping = snapshot.mapping
    basis, basis_explanation = snapshot.cost_basis, snapshot.cost_basis_explanation
    lines = [_line(record, mapping, basis) for record in records]
    lines = _filter_lines(lines, category=category, product=product, region=region)
    available_dates = [line["date"] for line in lines if line["date"]]
    actual_start = start_date or (min(available_dates) if available_dates else None)
    actual_end = end_date or (max(available_dates) if available_dates else None)
    if actual_start and actual_end and actual_start > actual_end:
        if start_date and not end_date:
            actual_end = actual_start
        elif end_date and not start_date:
            actual_start = actual_end
    current_period = (actual_start, actual_end) if actual_start and actual_end else None
    metric_period = (start_date or date.min, end_date or date.max) if start_date or end_date else None
    summary = snapshot.current

    previous = None
    if current_period:
        previous_start, previous_end = snapshot.previous_period
        previous_values = snapshot.previous
        comparable_current = _aggregate(lines, dataset, mapping, basis, basis_explanation,
                                        include_duplicates, current_period)
        comparisons = {}
        for key in ("total_revenue", "total_cost", "gross_profit", "total_orders", "units_sold", "average_order_value"):
            current_value, prior_value = comparable_current.get(key), previous_values.get(key)
            delta = current_value - prior_value if current_value is not None and prior_value is not None else None
            change = delta / abs(prior_value) if delta is not None and prior_value != 0 else None
            comparisons[key] = {"previous_value": prior_value, "change": delta, "change_percent": change}
        previous = {"start_date": previous_start.isoformat(), "end_date": previous_end.isoformat(), "metrics": comparisons}

    filtered_current = _aggregate(lines, dataset, mapping, basis, basis_explanation, include_duplicates, metric_period)
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in lines:
        row_date = line["date"]
        if row_date is None or (actual_start and row_date < actual_start) or (actual_end and row_date > actual_end):
            continue
        if granularity == "daily":
            key = row_date.isoformat()
        elif granularity == "weekly":
            monday = row_date - timedelta(days=row_date.weekday())
            key = monday.isoformat()
        else:
            key = row_date.strftime("%Y-%m")
        invalid, duplicate = _row_error_flags(line["record"])
        if invalid or (duplicate and not include_duplicates):
            continue
        buckets[key].append(line)
    series = []
    for key in sorted(buckets):
        agg = _aggregate(buckets[key], dataset, mapping, basis, basis_explanation, include_duplicates)
        series.append({"period": key, "revenue": agg["total_revenue"], "cost": agg["total_cost"],
                       "profit": agg["gross_profit"], "orders": agg["total_orders"], "quantity": agg["units_sold"]})

    dimensions = {
        "category": lambda r: r.product_category or "Uncategorized",
        "region": lambda r: r.region or "Unspecified",
        "product": lambda r: r.product_name or "Unnamed product",
    }
    breakdowns: dict[str, list[dict[str, Any]]] = {}
    for dimension in ("category", "region", "product"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for line in lines:
            record = line["record"]
            invalid, duplicate = _row_error_flags(record)
            if invalid or (duplicate and not include_duplicates):
                continue
            if metric_period and (line["date"] is None or not metric_period[0] <= line["date"] <= metric_period[1]):
                continue
            groups[dimensions[dimension](record)].append(line)
        rows = []
        for name, group in groups.items():
            agg = _aggregate(group, dataset, mapping, basis, basis_explanation, include_duplicates)
            revenue = agg["total_revenue"]
            share = revenue / filtered_current["total_revenue"] if revenue is not None and filtered_current["total_revenue"] else None
            rows.append({"name": name, "revenue": revenue, "cost": agg["total_cost"], "profit": agg["gross_profit"],
                         "quantity": agg["units_sold"], "orders": agg["total_orders"], "contribution_percent": share})
        breakdowns[dimension] = sorted(rows, key=lambda row: (row["revenue"] is not None, row["revenue"] or 0), reverse=True)
    for dimension in ("category", "region", "product"):
        breakdowns[dimension] = [item for item in breakdowns[dimension] if item["name"]]
    products = breakdowns["product"]
    return {
        "dataset_id": dataset.id,
        "filters": {"start_date": actual_start, "end_date": actual_end, "category": category,
                    "product": product, "region": region, "include_duplicates": include_duplicates},
        "summary": summary,
        "previous_period": previous,
        "timeseries": {"granularity": granularity, "items": series},
        "breakdowns": breakdowns,
        "products": {"top": products[:10], "bottom": list(reversed(products[-10:]))},
        "data_quality": {"total_rows": dataset.record_count, "excluded_invalid_rows": summary["excluded_invalid_rows"],
                         "excluded_duplicate_rows": summary["excluded_duplicate_rows"],
                         "included_rows": summary["row_count"], "missing_date_rows": summary["rows_missing_dates"]},
        "cost_basis": basis,
        "cost_basis_explanation": basis_explanation,
    }
