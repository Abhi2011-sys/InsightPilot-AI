"""Deterministic insight API coverage using hand-built CSV datasets."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.api.deps import get_db
from app.core.database import Base, enable_sqlite_foreign_keys


@pytest.fixture
def insight_client(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'insights.sqlite3').as_posix()}")
    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override_db
    # The endpoint tests need no lifespan work because they explicitly create
    # their isolated schema. Avoiding lifespan threads keeps local Windows
    # test shutdown deterministic.
    client = TestClient(main.app)
    yield client
    main.app.dependency_overrides.clear()
    engine.dispose()


HEADER = "Order ID,Order Date,Product Name,Product Category,Quantity,Unit Price,Revenue,Unit Cost,Customer ID,Region"


def _csv(rows):
    return (HEADER + "\n" + "\n".join(rows) + "\n").encode()


def _import(client, filename, content):
    preview = client.post("/api/imports/preview", files={"file": (filename, content, "text/csv")})
    assert preview.status_code == 200, preview.text
    result = client.post("/api/datasets/import", data={"mapping": json.dumps(preview.json()["mapping"])},
                         files={"file": (filename, content, "text/csv")})
    assert result.status_code == 201, result.text
    return result.json()["id"]


def _balanced_comparison_rows():
    rows = []
    products = [
        ("Mineral Sunscreen", "Sunscreen", "North", Decimal("100"), Decimal("50"), Decimal("81"), Decimal("80")),
        ("Vitamin Serum", "Serum", "South", Decimal("100"), Decimal("50"), Decimal("94.5"), Decimal("40")),
        ("Daily Moisturizer", "Moisturizer", "South", Decimal("100"), Decimal("50"), Decimal("94.5"), Decimal("40")),
    ]
    # 30 distinct orders per 30-day period; exactly 10 records per product.
    for period, dates in (("old", [(2025, 1, day) for day in range(30, 32)] +
                          [(2025, 2, day) for day in range(1, 29)]),
                         ("new", [(2025, 3, day) for day in range(1, 31)])):
        for index, (year, month, day) in enumerate(dates):
            product_index = index // 10
            name, category, region, old_rev, old_cost, new_rev, new_cost = products[product_index]
            if period == "new" and product_index == 2:
                region = "North"
            revenue = old_rev if period == "old" else new_rev
            cost = old_cost if period == "old" else new_cost
            if period == "new" and product_index == 0:
                revenue = Decimal("81")
            rows.append(f"{period}-{index:02d},%04d-%02d-%02d,%s,%s,1,%s,%s,%s,C-{period}-{index:02d},%s" %
                        (year, month, day, name, category, revenue, revenue, cost, region))
    return rows


def _thresholds(**changes):
    from app.services.insights import InsightThresholds
    values = {field: getattr(InsightThresholds(), field) for field in InsightThresholds.__dataclass_fields__}
    values.update(changes)
    return InsightThresholds(**values)


def test_endpoint_emits_rules_with_exact_metrics_threshold_and_response_contract(insight_client):
    dataset_id = _import(insight_client, "comparison.csv", _csv(_balanced_comparison_rows()))
    url = f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30"
    response = insight_client.get(url)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["dataset_id"] == dataset_id
    assert data["applied_filters"]["include_duplicates"] is False
    assert data["insight_counts"]["total"] == len(data["insights"])
    by_rule = {item["rule_id"]: item for item in data["insights"]}
    expected = {"revenue_change", "gross_profit_decline", "margin_deterioration",
                "average_order_value_change", "category_revenue_decline",
                "regional_revenue_growth", "product_low_margin", "product_high_margin",
                "product_revenue_concentration"}
    assert expected <= set(by_rule)

    revenue = by_rule["revenue_change"]
    assert Decimal(revenue["supporting_metrics"][0]["current_value"]) == Decimal("2700")
    assert Decimal(revenue["supporting_metrics"][0]["previous_value"]) == Decimal("3000")
    assert revenue["supporting_metrics"][0]["change_percent"] == "-0.1"
    assert revenue["comparison_period"] == {
        "current_start": "2025-03-01", "current_end": "2025-03-30",
        "previous_start": "2025-01-30", "previous_end": "2025-02-28",
    }
    margin = by_rule["margin_deterioration"]["supporting_metrics"][0]
    assert margin["change_unit"] == "percentage_points"
    assert Decimal(margin["change"]) < Decimal("-9.25")
    assert by_rule["margin_deterioration"]["triggering_rule"]["threshold"] == "5.00"
    for insight in data["insights"]:
        assert all(field in insight for field in (
            "insight_id", "rule_id", "title", "category", "severity", "supporting_metrics",
            "comparison_period", "observation_count", "triggering_rule",
            "explanation", "recommended_action", "data_limitations"))
    assert data["currency_code"] is None
    assert insight_client.get(url).json()["insights"] == data["insights"]


def test_revenue_growth_rule_is_positive_and_explainable(insight_client):
    rows = _balanced_comparison_rows()
    for index in range(30, len(rows)):
        columns = rows[index].split(",")
        columns[6] = str(Decimal(columns[6]) * Decimal("1.3"))
        columns[5] = columns[6]
        rows[index] = ",".join(columns)
    dataset_id = _import(insight_client, "growth.csv", _csv(rows))
    payload = insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    revenue = next(item for item in payload["insights"] if item["rule_id"] == "revenue_change")
    assert revenue["title"] == "Revenue growth detected"
    assert revenue["triggering_rule"]["operator"] == "change_percent>="
    assert revenue["supporting_metrics"][0]["current_value"] == "3510.00"
    assert revenue["supporting_metrics"][0]["change_percent"] == "0.17"


def test_significant_revenue_decline_boundary_selects_high_severity(insight_client):
    rows = _balanced_comparison_rows()
    for index in range(30, len(rows)):
        columns = rows[index].split(",")
        columns[6] = str(Decimal(columns[6]) * Decimal(5) / Decimal(6))
        columns[5] = columns[6]
        rows[index] = ",".join(columns)
    dataset_id = _import(insight_client, "significant-decline.csv", _csv(rows))
    payload = insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    decline = next(item for item in payload["insights"] if item["rule_id"] == "revenue_change")
    assert decline["severity"] == "high"
    assert decline["triggering_rule"]["threshold"] == "0.25"
    assert decline["supporting_metrics"][0]["change_percent"] == "-0.25"


def test_mapped_source_decimal_precision_survives_float_normalization(insight_client):
    rows = []
    periods = (["2025-01-30", "2025-01-31"] + [f"2025-02-{day:02d}" for day in range(1, 29)],
               [f"2025-03-{day:02d}" for day in range(1, 31)])
    for period_index, dates in enumerate(periods):
        amount = "0.1000000000000000001" if period_index == 0 else "0.09"
        for index, order_date in enumerate(dates):
            rows.append(f"{period_index}-{index},{order_date},Precision Serum,Serum,1,{amount},{amount},0.05,C-{period_index}-{index},North")
    dataset_id = _import(insight_client, "precision.csv", _csv(rows))
    payload = insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    revenue = next(item for item in payload["insights"] if item["rule_id"] == "revenue_change")
    metric = revenue["supporting_metrics"][0]
    assert Decimal(metric["previous_value"]) == Decimal("3.000000000000000003")
    assert Decimal(metric["current_value"]) == Decimal("2.70")
    assert Decimal(metric["change_percent"]) < Decimal("-0.10")


def test_rule_threshold_boundaries_and_percentage_point_units():
    from app.services.insights import (_aov_material, _at_least, _declines,
                                       _grows, _high_margin, _low_margin,
                                       _margin_deteriorates, _ratio_change)

    assert _ratio_change(Decimal("90"), Decimal("100")) == Decimal("-0.10")
    assert _ratio_change(Decimal("0"), Decimal("100")) == Decimal("-1")
    assert _ratio_change(Decimal("101"), Decimal("0")) is None
    assert _ratio_change(Decimal("90"), Decimal("-100")) is None
    assert _declines(Decimal("-0.10"), Decimal("0.10"))
    assert not _declines(Decimal("-0.0999"), Decimal("0.10"))
    assert _grows(Decimal("0.15"), Decimal("0.15"))
    assert not _grows(Decimal("0.1499"), Decimal("0.15"))
    assert _margin_deteriorates(Decimal("-0.05"), Decimal("0.05"))
    assert not _margin_deteriorates(Decimal("-0.0499"), Decimal("0.05"))
    assert _aov_material(Decimal("0.10"), Decimal("0.10"))
    assert _aov_material(Decimal("-0.10"), Decimal("0.10"))
    assert not _aov_material(Decimal("0.0999"), Decimal("0.10"))
    assert _low_margin(Decimal("0.1499"), Decimal("0.15"))
    assert not _low_margin(Decimal("0.15"), Decimal("0.15"))
    assert _high_margin(Decimal("0.4001"), Decimal("0.40"))
    assert not _high_margin(Decimal("0.40"), Decimal("0.40"))
    assert _at_least(Decimal("0.30"), Decimal("0.30"))
    assert not _at_least(Decimal("0.2999"), Decimal("0.30"))
    # Strict product margin boundaries are enforced by the rule comparison.
    thresholds = _thresholds(low_product_margin=Decimal("0.15"), high_product_margin=Decimal("0.40"))
    assert thresholds.low_product_margin == Decimal("0.15")
    assert thresholds.high_product_margin == Decimal("0.40")


def test_filtered_scope_and_minimum_observations_suppress_period_rules(insight_client):
    dataset_id = _import(insight_client, "balanced.csv", _csv(_balanced_comparison_rows()))
    response = insight_client.get(f"/api/analytics/{dataset_id}/insights?category=Sunscreen&start_date=2025-03-01&end_date=2025-03-30")
    assert response.status_code == 200
    payload = response.json()
    assert payload["applied_filters"]["category"] == "Sunscreen"
    assert not any(item["rule_id"] == "revenue_change" for item in payload["insights"])
    suppression = next(item for item in payload["suppression_reasons"] if item["rule_id"] == "revenue_change")
    assert "at least 30" in suppression["reason"]


def test_cost_and_order_identifier_requirements_suppress_dependent_rules(insight_client):
    content = ("Order Date,Product Name,Product Category,Quantity,Unit Price\n" +
               "\n".join(f"2025-03-{day:02d},Serum,Serum,1,10" for day in range(1, 12)) + "\n").encode()
    dataset_id = _import(insight_client, "minimal.csv", content)
    payload = insight_client.get(f"/api/analytics/{dataset_id}/insights").json()
    rules = {item["rule_id"] for item in payload["insights"]}
    assert "product_low_margin" not in rules and "product_high_margin" not in rules
    assert any("AOV" in item["reason"] or "Order IDs" in item["reason"] for item in payload["suppression_reasons"])
    assert any(item["rule_id"] == "product_low_margin" and "cost" in item["reason"].casefold()
               for item in payload["suppression_reasons"])


def test_zero_and_negative_revenue_suppress_undefined_change_and_concentration(insight_client):
    rows = []
    for period, day, amount in (("old", "2025-01-30", "0"), ("new", "2025-03-01", "-10")):
        for i in range(30):
            rows.append(f"{period}-{i},{day},Item-{i%3},Group,1,10,{amount},5,C-{period}-{i},North")
    dataset_id = _import(insight_client, "signed.csv", _csv(rows))
    payload = insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    ids = {item["rule_id"] for item in payload["insights"]}
    assert "revenue_change" not in ids
    assert "product_revenue_concentration" not in ids
    assert any("positive prior-period revenue" in item["reason"] for item in payload["suppression_reasons"])


def test_duplicate_handling_invalid_exclusions_filter_parity_and_dataset_isolation(insight_client):
    base = _balanced_comparison_rows()
    duplicate = base[-1]
    invalid = "bad-1,2025-03-02,Invalid,Group,nope,10,10,5,C-bad,North"
    dataset_one = _import(insight_client, "with-issues.csv", _csv(base + [duplicate, invalid]))
    dataset_two = _import(insight_client, "other.csv", _csv([
        f"other-{i},2025-03-{i+1:02d},Other,Other,1,1,999,0,OC-{i},West" for i in range(30)
    ]))
    default = insight_client.get(f"/api/analytics/{dataset_one}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    included = insight_client.get(f"/api/analytics/{dataset_one}/insights?start_date=2025-03-01&end_date=2025-03-30&include_duplicates=true").json()
    other = insight_client.get(f"/api/analytics/{dataset_two}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    # The reusable validator flags both rows in an exact-duplicate pair.
    assert default["data_exclusions"]["duplicate_rows"] == 2
    assert default["data_exclusions"]["invalid_rows"] == 1
    assert "data_quality_warning_rate" in {item["rule_id"] for item in default["insights"]}
    assert included["data_exclusions"]["duplicate_rows"] == 0
    assert default["applied_filters"]["include_duplicates"] is False
    assert included["applied_filters"]["include_duplicates"] is True
    assert default["dataset_id"] != other["dataset_id"]
    assert all(metric.get("current_value") != "29970" for insight in default["insights"] for metric in insight["supporting_metrics"])


def test_environment_threshold_validation():
    from pydantic import ValidationError
    from app.core.config import Settings

    configured = Settings(_env_file=None, insight_revenue_decline=Decimal("0.12"))
    assert configured.insight_revenue_decline == Decimal("0.12")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, insight_low_product_margin=Decimal("1.2"))
    with pytest.raises(ValidationError):
        Settings(_env_file=None, insight_top_three_concentration=Decimal("0.2"),
                 insight_single_product_concentration=Decimal("0.3"))


def test_currency_setting_is_display_only_and_dashboard_shape_unchanged(insight_client):
    dataset_id = _import(insight_client, "balanced.csv", _csv(_balanced_comparison_rows()))
    assert insight_client.patch(f"/api/analytics/{dataset_id}/settings", json={"currency_code": "INR"}).status_code == 200
    insights = insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-01&end_date=2025-03-30").json()
    assert insights["currency_code"] == "INR"
    dashboard = insight_client.get(f"/api/analytics/{dataset_id}/dashboard?start_date=2025-03-01&end_date=2025-03-30").json()
    assert set(dashboard) >= {"dataset_id", "filters", "summary", "previous_period", "timeseries", "breakdowns", "products", "data_quality", "cost_basis"}
    assert "_decimal_metrics" not in dashboard["summary"]
    assert "_selected_lines" not in dashboard["summary"]


def test_insight_endpoint_validates_dataset_and_date_order(insight_client):
    assert insight_client.get("/api/analytics/unknown/insights").status_code == 404
    # Existing router validation is retained for the new route.
    dataset_id = _import(insight_client, "small.csv", _csv(["O,2025-03-01,P,C,1,1,1,0,C1,R"]))
    assert insight_client.get(f"/api/analytics/{dataset_id}/insights?start_date=2025-03-02&end_date=2025-03-01").status_code == 422


def test_five_thousand_row_sample_generates_repeatable_insights_in_isolated_database(insight_client):
    sample = Path(__file__).parents[2] / "sample_data" / "synthetic_indian_skincare_sales.csv"
    dataset_id = _import(insight_client, sample.name, sample.read_bytes())
    first = insight_client.get(f"/api/analytics/{dataset_id}/insights")
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["data_exclusions"]["included_rows"] == 5000
    assert payload["dataset_id"] == dataset_id
    ids = [item["insight_id"] for item in payload["insights"]]
    assert len(ids) == len(set(ids))
    assert insight_client.get(f"/api/analytics/{dataset_id}/insights").json()["insights"] == payload["insights"]
