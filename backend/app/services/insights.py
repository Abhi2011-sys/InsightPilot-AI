"""Explainable business rules using the shared Decimal analytics snapshot."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
from typing import Any

from app.core.config import settings
from app.core.models import Dataset, SalesRecord
from app.services.analytics import AnalyticsSnapshot, build_analytics_snapshot


ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class InsightThresholds:
    revenue_decline: Decimal = Decimal("0.10")
    significant_revenue_decline: Decimal = Decimal("0.25")
    revenue_growth: Decimal = Decimal("0.15")
    gross_profit_decline: Decimal = Decimal("0.10")
    margin_deterioration_pp: Decimal = Decimal("0.05")
    low_product_margin: Decimal = Decimal("0.15")
    high_product_margin: Decimal = Decimal("0.40")
    single_product_concentration: Decimal = Decimal("0.30")
    top_three_concentration: Decimal = Decimal("0.60")
    category_decline: Decimal = Decimal("0.15")
    regional_growth: Decimal = Decimal("0.20")
    aov_change: Decimal = Decimal("0.10")
    data_quality_warning_rate: Decimal = Decimal("0.05")
    minimum_period_orders: int = 30
    minimum_segment_records: int = 10

    @classmethod
    def configured(cls) -> "InsightThresholds":
        return cls(
            revenue_decline=settings.insight_revenue_decline,
            significant_revenue_decline=settings.insight_significant_revenue_decline,
            revenue_growth=settings.insight_revenue_growth,
            gross_profit_decline=settings.insight_gross_profit_decline,
            margin_deterioration_pp=settings.insight_margin_deterioration_pp,
            low_product_margin=settings.insight_low_product_margin,
            high_product_margin=settings.insight_high_product_margin,
            single_product_concentration=settings.insight_single_product_concentration,
            top_three_concentration=settings.insight_top_three_concentration,
            category_decline=settings.insight_category_decline,
            regional_growth=settings.insight_regional_growth,
            aov_change=settings.insight_aov_change,
            data_quality_warning_rate=settings.insight_data_quality_warning_rate,
            minimum_period_orders=settings.insight_minimum_period_orders,
            minimum_segment_records=settings.insight_minimum_segment_records,
        )


def _d(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _metrics(aggregate: dict[str, Any]) -> dict[str, Decimal | None]:
    return aggregate.get("_decimal_metrics", {})


def _records(aggregate: dict[str, Any]) -> list[dict[str, Any]]:
    return aggregate.get("_selected_lines", [])


def _orders(aggregate: dict[str, Any], mapping: dict[str, str | None]) -> int:
    selected = _records(aggregate)
    if mapping.get("order_id"):
        ids = {line["record"].order_id for line in selected if line["record"].order_id}
        if ids:
            return len(ids)
    return len(selected)


def _scoped_exclusions(snapshot: AnalyticsSnapshot) -> dict[str, int]:
    invalid = duplicates = unassigned = excluded_rows = 0
    for line in snapshot.filtered_lines:
        record = line["record"]
        try:
            issues = json.loads(record.row_errors_json or "[]")
        except (TypeError, json.JSONDecodeError):
            issues = []
        is_invalid = any(issue.get("severity", "error") == "error" for issue in issues)
        is_duplicate = any(issue.get("code") == "duplicate_record" for issue in issues)
        if snapshot.date_filter_applied:
            row_date = line["date"]
            start = snapshot.filters["start_date"]
            end = snapshot.filters["end_date"]
            if row_date is None:
                excluded = is_invalid or (is_duplicate and not snapshot.filters["include_duplicates"])
                unassigned += int(excluded)
                excluded_rows += int(excluded)
                continue
            if start and row_date < start or end and row_date > end:
                continue
        invalid += int(is_invalid)
        exclude_duplicate = is_duplicate and not snapshot.filters["include_duplicates"]
        duplicates += int(exclude_duplicate)
        excluded_rows += int(is_invalid or exclude_duplicate)
    return {"invalid_rows": invalid, "duplicate_rows": duplicates,
            "unassigned_date_exclusions": unassigned, "excluded_rows": excluded_rows}


def _period_text(period: tuple | None) -> str:
    if not period:
        return "No comparable date range is available."
    return f"{period[0].isoformat()} through {period[1].isoformat()}"


def _ratio_change(current: Decimal | None, previous: Decimal | None) -> Decimal | None:
    if current is None or previous is None or previous <= ZERO or current < ZERO:
        return None
    return (current - previous) / abs(previous)


def _profit_change(current: Decimal | None, previous: Decimal | None) -> Decimal | None:
    if current is None or previous is None or previous <= ZERO:
        return None
    return (current - previous) / abs(previous)


def _all_rows_have_order_ids(aggregate: dict[str, Any]) -> bool:
    rows = _records(aggregate)
    return bool(rows) and all(line["record"].order_id for line in rows)


def _declines(change: Decimal | None, threshold: Decimal) -> bool:
    return change is not None and change <= -threshold


def _grows(change: Decimal | None, threshold: Decimal) -> bool:
    return change is not None and change >= threshold


def _margin_deteriorates(change_pp: Decimal | None, threshold: Decimal) -> bool:
    return change_pp is not None and change_pp <= -threshold


def _aov_material(change: Decimal | None, threshold: Decimal) -> bool:
    return change is not None and abs(change) >= threshold


def _low_margin(margin: Decimal | None, threshold: Decimal) -> bool:
    return margin is not None and margin < threshold


def _high_margin(margin: Decimal | None, threshold: Decimal) -> bool:
    return margin is not None and margin > threshold


def _at_least(value: Decimal | None, threshold: Decimal) -> bool:
    return value is not None and value >= threshold


def _comparison(snapshot: AnalyticsSnapshot) -> dict[str, Any] | None:
    if not snapshot.current_period or not snapshot.previous_period:
        return None
    current_orders = _orders(snapshot.comparison_current, snapshot.mapping)
    previous_orders = _orders(snapshot.previous or {}, snapshot.mapping)
    return {
        "current_start": snapshot.current_period[0], "current_end": snapshot.current_period[1],
        "previous_start": snapshot.previous_period[0], "previous_end": snapshot.previous_period[1],
        "current_orders": current_orders, "previous_orders": previous_orders,
    }


def _metric(key: str, label: str, current: Decimal | int | None, *, unit: str,
            observations: int, previous: Decimal | int | None = None,
            change: Decimal | int | None = None, change_percent: Decimal | None = None,
            change_unit: str | None = None) -> dict[str, Any]:
    return {"key": key, "label": label, "current_value": current, "previous_value": previous,
            "change": change, "change_percent": change_percent, "unit": unit,
            "change_unit": change_unit, "observation_count": observations}


def _insight(snapshot: AnalyticsSnapshot, *, rule_id: str, title: str, category: str,
             severity: str, metrics: list[dict[str, Any]], threshold: Decimal | int,
             operator: str, observed: Decimal | int, explanation: str, action: str,
             limitations: list[str], observation_count: int, comparison: dict[str, Any] | None,
             entity: str = "") -> dict[str, Any]:
    identity = "|".join((snapshot.dataset_id, rule_id, entity,
                         json.dumps(snapshot.filters, sort_keys=True, default=str),
                         _period_text(snapshot.current_period), _period_text(snapshot.previous_period)))
    stable = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    period = None
    if comparison:
        period = {key: comparison[key] for key in
                  ("current_start", "current_end", "previous_start", "previous_end")}
    return {
        "insight_id": f"{rule_id}:{stable}", "rule_id": rule_id, "title": title,
        "category": category, "severity": severity, "supporting_metrics": metrics,
        "comparison_period": period, "observation_count": observation_count,
        "triggering_rule": {"threshold": threshold, "operator": operator,
                            "observed_value": observed,
                            "summary": f"Observed {observed} {operator} configured threshold {threshold}."},
        "explanation": explanation, "recommended_action": action,
        "data_limitations": sorted(set(limitations)),
    }


def generate_insights(snapshot: AnalyticsSnapshot, thresholds: InsightThresholds | None = None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Generate stable, non-causal insights from an already-filtered snapshot."""
    t = thresholds or InsightThresholds.configured()
    insights: list[dict[str, Any]] = []
    suppressed: list[dict[str, str]] = []
    compare = _comparison(snapshot)
    current = snapshot.comparison_current
    previous = snapshot.previous or {}
    cmetrics, pmetrics = _metrics(current), _metrics(previous)
    current_rows = len(_records(current))
    previous_rows = len(_records(previous))
    period_ready = bool(compare and compare["current_orders"] >= t.minimum_period_orders
                        and compare["previous_orders"] >= t.minimum_period_orders)
    period_reason = ("A same-duration comparison period is unavailable." if not compare else
                     f"Both periods need at least {t.minimum_period_orders} observations; current has "
                     f"{compare['current_orders']} and previous has {compare['previous_orders']}.")
    limitations = []
    if snapshot.mapping.get("order_id") is None:
        limitations.append("Order IDs are unavailable; record counts may stand in for order observations.")
    if any(line["date"] is None for line in _records(snapshot.current)):
        limitations.append("Rows without valid dates cannot be assigned to comparison periods.")
    if any((line["revenue"] or ZERO) < ZERO for aggregate in (snapshot.comparison_current, snapshot.previous or {})
           for line in _records(aggregate)):
        limitations.append("Negative signed revenue is retained, but refund status and treatment are not inferred.")
    if snapshot.cost_basis is None:
        limitations.append(snapshot.cost_basis_explanation)

    if not period_ready:
        for rule in ("revenue_change", "gross_profit_decline", "margin_deterioration", "category_revenue_decline", "regional_revenue_growth", "average_order_value_change"):
            suppressed.append({"rule_id": rule, "reason": period_reason})
    else:
        revenue, prior_revenue = cmetrics.get("total_revenue"), pmetrics.get("total_revenue")
        revenue_change = _ratio_change(revenue, prior_revenue)
        if revenue is None or prior_revenue is None or revenue_change is None:
            suppressed.append({"rule_id": "revenue_change", "reason": "Revenue comparison requires a positive prior-period revenue denominator and usable revenue in both periods."})
        elif _declines(revenue_change, t.revenue_decline) or _grows(revenue_change, t.revenue_growth):
            decline = _declines(revenue_change, t.revenue_decline)
            threshold = (t.significant_revenue_decline if decline and revenue_change <= -t.significant_revenue_decline
                         else t.revenue_decline if decline else t.revenue_growth)
            insights.append(_insight(
                snapshot, rule_id="revenue_change", title="Revenue decline detected" if decline else "Revenue growth detected",
                category="revenue", severity="high" if decline and abs(revenue_change) >= t.significant_revenue_decline else "warning" if decline else "opportunity",
                metrics=[_metric("revenue", "Revenue", revenue, unit="currency", observations=current_rows,
                                 previous=prior_revenue, change=revenue - prior_revenue,
                                 change_percent=revenue_change)],
                threshold=threshold, operator="change_percent<=" if decline else "change_percent>=",
                observed=revenue_change, explanation=f"Revenue changed by {revenue_change * ONE_HUNDRED:.2f}% from "
                f"{prior_revenue} to {revenue} across the immediately preceding equal-duration period.",
                action="Review the underlying order, product and channel mix for this period, then validate a targeted response against subsequent data.",
                limitations=limitations + ["A revenue change describes movement only; this comparison does not identify its cause."],
                observation_count=current_rows, comparison=compare,
            ))

        profit, prior_profit = cmetrics.get("gross_profit"), pmetrics.get("gross_profit")
        profit_change = _profit_change(profit, prior_profit)
        if profit is None or prior_profit is None or profit_change is None:
            suppressed.append({"rule_id": "gross_profit_decline", "reason": "Gross profit comparison requires complete, interpretable cost data and positive prior gross profit."})
        elif _declines(profit_change, t.gross_profit_decline):
            insights.append(_insight(snapshot, rule_id="gross_profit_decline", title="Gross profit declined", category="profitability", severity="warning",
                metrics=[_metric("gross_profit", "Gross profit", profit, unit="currency", observations=current_rows, previous=prior_profit, change=profit-prior_profit, change_percent=profit_change)],
                threshold=t.gross_profit_decline, operator="change_percent<=", observed=profit_change,
                explanation=f"Gross profit changed by {profit_change * ONE_HUNDRED:.2f}% with the dataset's configured cost basis.",
                action="Review product-level cost and sales mix, and confirm the mapped cost basis before changing pricing.",
                limitations=limitations + ["This change is descriptive and does not identify the cause."], observation_count=current_rows, comparison=compare))

        margin, prior_margin = cmetrics.get("profit_margin"), pmetrics.get("profit_margin")
        margin_delta = margin - prior_margin if margin is not None and prior_margin is not None else None
        if (cmetrics.get("total_revenue") is None or pmetrics.get("total_revenue") is None
                or cmetrics.get("total_revenue") <= ZERO or pmetrics.get("total_revenue") <= ZERO
                or margin_delta is None):
            suppressed.append({"rule_id": "margin_deterioration", "reason": "Margin comparison requires complete costs, positive revenue, and both period margins."})
        elif _margin_deteriorates(margin_delta, t.margin_deterioration_pp):
            insights.append(_insight(snapshot, rule_id="margin_deterioration", title="Gross margin deteriorated", category="profitability", severity="warning",
                metrics=[_metric("gross_margin", "Gross margin", margin, unit="percent", observations=current_rows, previous=prior_margin, change=margin_delta * ONE_HUNDRED, change_percent=None, change_unit="percentage_points")],
                threshold=t.margin_deterioration_pp * ONE_HUNDRED, operator="change_pp<=", observed=margin_delta * ONE_HUNDRED,
                explanation=f"Aggregate gross margin changed by {margin_delta * ONE_HUNDRED:.2f} percentage points; margin is total gross profit divided by total revenue in each period.",
                action="Validate costs and discounting for the affected period, then review margin by product before adjusting commercial terms.",
                limitations=limitations + ["Margin is an aggregate ratio, not an average of row margins."], observation_count=current_rows, comparison=compare))

        if snapshot.mapping.get("order_id") and _all_rows_have_order_ids(current) and _all_rows_have_order_ids(previous):
            aov, prior_aov = cmetrics.get("average_order_value"), pmetrics.get("average_order_value")
            aov_change = _ratio_change(aov, prior_aov)
            if aov_change is None:
                suppressed.append({"rule_id": "average_order_value_change", "reason": "AOV comparison needs positive prior-period AOV and non-zero order counts in both periods."})
            elif _aov_material(aov_change, t.aov_change):
                insights.append(_insight(snapshot, rule_id="average_order_value_change", title="Average order value increased" if aov_change > 0 else "Average order value decreased", category="customer_value", severity="opportunity" if aov_change > 0 else "warning",
                    metrics=[_metric("average_order_value", "Average order value", aov, unit="currency", observations=compare["current_orders"], previous=prior_aov, change=aov-prior_aov, change_percent=aov_change)],
                    threshold=t.aov_change, operator="change_percent>=" if aov_change > 0 else "abs(change_percent)>=", observed=aov_change,
                    explanation=f"Revenue per distinct order changed by {aov_change * ONE_HUNDRED:.2f}% between the comparison periods.",
                    action="Review basket composition and order counts to understand the observed movement; validate any merchandising test with later periods.",
                    limitations=limitations + ["This metric is revenue per order and does not establish why basket value changed."], observation_count=compare["current_orders"], comparison=compare))
        elif not snapshot.mapping.get("order_id"):
            suppressed.append({"rule_id": "average_order_value_change", "reason": "Order IDs are not mapped, so distinct-order AOV cannot be verified."})
        else:
            suppressed.append({"rule_id": "average_order_value_change", "reason": "Every included row in both periods needs a non-empty order ID so revenue is not divided by a partial order count."})

    if not snapshot.mapping.get("order_id"):
        suppressed.append({"rule_id": "average_order_value_change", "reason": "Order IDs are unavailable; a record-count average is not presented as order value."})
    if snapshot.cost_basis is None or current.get("rows_missing_cost", 0) > 0:
        cost_reason = snapshot.cost_basis_explanation if snapshot.cost_basis is None else (
            f"Cost is incomplete for {current['rows_missing_cost']} included row(s); cost-dependent insights are withheld.")
        for rule in ("gross_profit_decline", "margin_deterioration", "product_low_margin", "product_high_margin"):
            suppressed.append({"rule_id": rule, "reason": cost_reason})

    # Category and region comparisons use the same line-level filters and
    # group aggregates; only groups sufficiently represented in both periods qualify.
    if period_ready:
        if any(len(_records(group)) < t.minimum_segment_records
               or len(_records(snapshot.previous_groups["category"].get(name, {}))) < t.minimum_segment_records
               for name, group in snapshot.current_groups["category"].items()):
            suppressed.append({"rule_id": "category_revenue_decline", "reason":
                               f"Category comparisons with fewer than {t.minimum_segment_records} records in either period are omitted."})
        if any(len(_records(group)) < t.minimum_segment_records
               or len(_records(snapshot.previous_groups["region"].get(name, {}))) < t.minimum_segment_records
               for name, group in snapshot.current_groups["region"].items()):
            suppressed.append({"rule_id": "regional_revenue_growth", "reason":
                               f"Regional comparisons with fewer than {t.minimum_segment_records} records in either period are omitted."})
        for name, group in snapshot.current_groups["category"].items():
            old = snapshot.previous_groups["category"].get(name)
            n = len(_records(group)); old_n = len(_records(old or {}))
            if n < t.minimum_segment_records or old_n < t.minimum_segment_records:
                continue
            now, before = _metrics(group).get("total_revenue"), _metrics(old or {}).get("total_revenue")
            change = _ratio_change(now, before)
            if change is not None and change <= -t.category_decline:
                insights.append(_insight(snapshot, rule_id="category_revenue_decline", title=f"Revenue declined for {name}", category="category", severity="warning",
                    metrics=[_metric("revenue", "Category revenue", now, unit="currency", observations=n, previous=before, change=now-before, change_percent=change)],
                    threshold=t.category_decline, operator="change_percent<=", observed=change,
                    explanation=f"Revenue for category {name} changed by {change * ONE_HUNDRED:.2f}% and had at least {t.minimum_segment_records} records in each period.",
                    action="Review this category's product mix and availability, then validate any intervention against later sales data.",
                    limitations=limitations + ["The comparison identifies a decline but not its cause."], observation_count=n, comparison=compare, entity=name))

        for name, group in snapshot.current_groups["region"].items():
            old = snapshot.previous_groups["region"].get(name)
            n = len(_records(group)); old_n = len(_records(old or {}))
            if n < t.minimum_segment_records or old_n < t.minimum_segment_records:
                continue
            now, before = _metrics(group).get("total_revenue"), _metrics(old or {}).get("total_revenue")
            change = _ratio_change(now, before)
            if change is not None and change >= t.regional_growth:
                insights.append(_insight(snapshot, rule_id="regional_revenue_growth", title=f"Revenue grew in {name}", category="regional", severity="opportunity",
                    metrics=[_metric("revenue", "Regional revenue", now, unit="currency", observations=n, previous=before, change=now-before, change_percent=change)],
                    threshold=t.regional_growth, operator="change_percent>=", observed=change,
                    explanation=f"Revenue in {name} changed by {change * ONE_HUNDRED:.2f}% with at least {t.minimum_segment_records} records in each period.",
                    action="Assess whether a small, measurable regional test is warranted and compare results with a future period.",
                    limitations=limitations + ["Growth is observed in this filtered dataset and does not establish regional demand or its cause."], observation_count=n, comparison=compare, entity=name))

    # Product margin and concentration are current-period rules, independent of
    # the presence of a prior comparison period.
    product_groups = snapshot.current_groups["product"]
    product_rows = [(name, agg, len(_records(agg))) for name, agg in product_groups.items()]
    if any(n < t.minimum_segment_records for _, _, n in product_rows):
        for rule in ("product_low_margin", "product_high_margin"):
            suppressed.append({"rule_id": rule, "reason":
                               f"Product margin rules omit products with fewer than {t.minimum_segment_records} included records."})
    for name, aggregate, n in product_rows:
        if n < t.minimum_segment_records:
            continue
        values = _metrics(aggregate)
        rev, cost, profit, margin = (values.get("total_revenue"), values.get("total_cost"),
                                     values.get("gross_profit"), values.get("profit_margin"))
        if cost is None or margin is None or rev is None or rev <= ZERO:
            continue
        if _low_margin(margin, t.low_product_margin):
            insights.append(_insight(snapshot, rule_id="product_low_margin", title=f"Low gross margin: {name}", category="product", severity="warning",
                metrics=[_metric("gross_margin", "Product gross margin", margin, unit="percent", observations=n), _metric("revenue", "Product revenue", rev, unit="currency", observations=n), _metric("gross_profit", "Product gross profit", profit, unit="currency", observations=n)],
                threshold=t.low_product_margin, operator="<", observed=margin,
                explanation=f"The product's aggregate gross margin is {margin * ONE_HUNDRED:.2f}%, below the configured threshold, using {snapshot.cost_basis} cost.",
                action="Verify the product's cost and discount inputs, then review pricing or sourcing options.",
                limitations=limitations + ["Product margin is withheld where any included product cost is unavailable."], observation_count=n, comparison=None, entity=name))
        elif _high_margin(margin, t.high_product_margin):
            insights.append(_insight(snapshot, rule_id="product_high_margin", title=f"High gross margin: {name}", category="product", severity="opportunity",
                metrics=[_metric("gross_margin", "Product gross margin", margin, unit="percent", observations=n), _metric("revenue", "Product revenue", rev, unit="currency", observations=n), _metric("gross_profit", "Product gross profit", profit, unit="currency", observations=n)],
                threshold=t.high_product_margin, operator=">", observed=margin,
                explanation=f"The product's aggregate gross margin is {margin * ONE_HUNDRED:.2f}%, above the configured threshold, using {snapshot.cost_basis} cost.",
                action="Review whether this product's availability and merchandising merit a controlled test; monitor margin and volume together.",
                limitations=limitations, observation_count=n, comparison=None, entity=name))

    positive_revenue = [(name, _metrics(agg).get("total_revenue")) for name, agg, _ in product_rows
                        if _metrics(agg).get("total_revenue") is not None
                        and _metrics(agg).get("total_revenue") > ZERO]
    sufficiently_observed_products = sum(n >= t.minimum_segment_records for _, _, n in product_rows)
    total_revenue = _metrics(current).get("total_revenue")
    has_negative = any((line["revenue"] or ZERO) < ZERO for line in _records(current))
    if total_revenue is None or total_revenue <= ZERO or has_negative:
        suppressed.append({"rule_id": "product_revenue_concentration", "reason": "Concentration is suppressed when total revenue is non-positive or product revenue includes negative signed values."})
    elif sufficiently_observed_products < 3:
        suppressed.append({"rule_id": "product_revenue_concentration", "reason": "At least three sufficiently observed products are required to evaluate concentration."})
    else:
        ranked = sorted(positive_revenue, key=lambda item: (-item[1], item[0].casefold()))
        top_one = ranked[0][1] / total_revenue
        top_three = sum((value for _, value in ranked[:3]), ZERO) / total_revenue
        if _at_least(top_one, t.single_product_concentration) or _at_least(top_three, t.top_three_concentration):
            use_top_one = _at_least(top_one, t.single_product_concentration)
            share, threshold, count, label = ((top_one, t.single_product_concentration, 1, "top product") if use_top_one
                                               else (top_three, t.top_three_concentration, 3, "top three products"))
            insights.append(_insight(snapshot, rule_id="product_revenue_concentration", title="Product revenue concentration risk", category="concentration", severity="warning",
                metrics=[_metric("product_revenue_share", f"{label.title()} revenue share", share, unit="share", observations=current_rows), _metric("revenue", "Total revenue", total_revenue, unit="currency", observations=current_rows)],
                threshold=threshold, operator=">=", observed=share,
                explanation=f"{label.capitalize()} contribute {share * ONE_HUNDRED:.2f}% of filtered revenue; concentration is based on positive product revenue.",
                action="Review the exposure and consider a measured assortment or inventory resilience test.",
                limitations=limitations + ["Concentration describes revenue mix and does not predict future loss."], observation_count=current_rows, comparison=None,
                entity=f"top-{count}"))

    # Scope quality exclusions to date/dimension filters. Invalid or duplicate
    # rows with no usable date are disclosed separately because they cannot be
    # assigned to a requested date range.
    scoped_exclusions = _scoped_exclusions(snapshot)
    total_population = current["row_count"] + scoped_exclusions["excluded_rows"]
    quality_count = scoped_exclusions["excluded_rows"] + current.get("rows_missing_cost", 0)
    quality_rate = Decimal(quality_count) / Decimal(total_population) if total_population else None
    if quality_rate is None:
        suppressed.append({"rule_id": "data_quality_warning_rate", "reason": "No records are available in the selected dataset/filter scope."})
    elif _at_least(quality_rate, t.data_quality_warning_rate) and quality_count:
        insights.append(_insight(snapshot, rule_id="data_quality_warning_rate", title="Data quality issues affect analysis", category="data_quality", severity="warning",
            metrics=[_metric("quality_issue_rate", "Affected-row rate", quality_rate, unit="percent", observations=total_population),
                     _metric("invalid_rows", "Invalid rows excluded", scoped_exclusions["invalid_rows"], unit="count", observations=total_population),
                     _metric("duplicate_rows", "Duplicate rows excluded", scoped_exclusions["duplicate_rows"], unit="count", observations=total_population),
                     _metric("rows_missing_cost", "Rows missing usable cost", current.get("rows_missing_cost", 0), unit="count", observations=current_rows)],
            threshold=t.data_quality_warning_rate, operator=">=", observed=quality_rate,
            explanation=f"{quality_count} of {total_population} rows ({quality_rate * ONE_HUNDRED:.2f}%) are excluded or lack usable costs.",
            action="Review the dataset validation report and correct source mappings or values before relying on affected profit metrics.",
            limitations=limitations + ["The rate combines invalid/duplicate exclusions and missing cost rows; a row with multiple issues is counted once only when excluded."],
            observation_count=total_population, comparison=None))

    # Deduplicate by rule/entity, then use a stable severity and identifier order.
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for insight in insights:
        key = (insight["rule_id"], insight["insight_id"])
        unique[key] = insight
    severity_order = {"high": 0, "warning": 1, "opportunity": 2, "info": 3}
    ordered = sorted(unique.values(), key=lambda item: (severity_order[item["severity"]], item["category"], item["rule_id"], item["title"].casefold(), item["insight_id"]))
    # Do not return duplicate suppression entries from multiple checks.
    reasons = sorted({(item["rule_id"], item["reason"]) for item in suppressed})
    return ordered, [{"rule_id": rule, "reason": reason} for rule, reason in reasons]


def build_insights(dataset: Dataset, records: list[SalesRecord], *, start_date=None, end_date=None,
                   category=None, product=None, region=None, include_duplicates=False,
                   cost_basis_override=None, currency_code=None,
                   thresholds: InsightThresholds | None = None) -> dict[str, Any]:
    snapshot = build_analytics_snapshot(
        dataset, records, start_date=start_date, end_date=end_date, category=category,
        product=product, region=region, include_duplicates=include_duplicates,
        cost_basis_override=cost_basis_override,
    )
    insights, suppressions = generate_insights(snapshot, thresholds)
    counts: dict[str, int] = {key: 0 for key in ("total", "high", "warning", "opportunity", "info")}
    counts["total"] = len(insights)
    for insight in insights:
        counts[insight["severity"]] += 1
    current = snapshot.current
    scoped_exclusions = _scoped_exclusions(snapshot)
    return {
        "dataset_id": dataset.id, "currency_code": currency_code,
        "applied_filters": snapshot.filters,
        "data_exclusions": {
            "invalid_rows": scoped_exclusions["invalid_rows"],
            "duplicate_rows": scoped_exclusions["duplicate_rows"],
            "unassigned_date_exclusions": scoped_exclusions["unassigned_date_exclusions"],
            "included_rows": current["row_count"],
            "rows_missing_dates": current["rows_missing_dates"],
            "rows_missing_cost": current["rows_missing_cost"],
            "derived_revenue_rows": current["derived_revenue_rows"],
        },
        "insight_counts": counts, "suppression_reasons": suppressions,
        "insights": insights,
    }
