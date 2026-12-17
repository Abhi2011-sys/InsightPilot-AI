"""Small hand-calculated API analytics checks and a 5k isolated sample workflow."""

import csv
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
def analytics_client(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'analytics.sqlite3').as_posix()}")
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
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()
    engine.dispose()


def _import(client, filename, content: bytes) -> dict:
    preview = client.post("/api/imports/preview", files={"file": (filename, content, "text/csv")})
    assert preview.status_code == 200, preview.text
    response = client.post("/api/datasets/import", data={"mapping": json.dumps(preview.json()["mapping"])},
                           files={"file": (filename, content, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def _sales_csv(rows: list[str], header: str | None = None) -> bytes:
    head = header or "Order ID,Order Date,Product Name,Product Category,Quantity,Unit Price,Revenue,Unit Cost,Customer ID,Region"
    return (head + "\n" + "\n".join(rows) + "\n").encode()


def test_kpis_filters_duplicates_and_previous_period(analytics_client):
    client = analytics_client
    duplicate = "O-2,2025-01-02,Sun Cream,Skin,1,40,40,10,C-2,North"
    content = _sales_csv([
        "O-1,2025-01-03,Sun Cream,Skin,2,100,180,30,C-1,North",
        "O-1,2025-01-04,Face Wash,Cleanser,1,50,,20,C-1,South",
        "O-4,2025-01-02,Vitamin Serum,Serum,1,40,40,10,C-4,East",
        duplicate,
        "O-3,not-a-date,Bad Row,Skin,nope,20,20,5,C-3,North",
        duplicate,
    ])
    dataset = _import(client, "calculation-fixture.csv", content)
    dataset_id = dataset["id"]
    response = client.get(f"/api/analytics/{dataset_id}/dashboard?start_date=2025-01-03&end_date=2025-01-04&granularity=daily")
    assert response.status_code == 200, response.text
    data = response.json()
    summary = data["summary"]
    assert summary["total_revenue"] == pytest.approx(230)
    assert summary["total_cost"] == pytest.approx(80)
    assert summary["gross_profit"] == pytest.approx(150)
    assert summary["profit_margin"] == pytest.approx(150 / 230)
    assert summary["total_orders"] == 1  # two line items, one order identifier
    assert summary["units_sold"] == pytest.approx(3)
    assert summary["average_order_value"] == pytest.approx(230)
    assert summary["unique_customers"] == 1
    assert summary["derived_revenue_rows"] == 1
    assert summary["excluded_invalid_rows"] == 1
    assert summary["excluded_duplicate_rows"] == 2
    assert summary["rows_missing_dates"] == 0
    previous_revenue = data["previous_period"]["metrics"]["total_revenue"]
    assert previous_revenue == {"previous_value": 40.0, "change": 190.0, "change_percent": 4.75}
    assert [row["period"] for row in data["timeseries"]["items"]] == ["2025-01-03", "2025-01-04"]
    assert data["breakdowns"]["category"][0]["name"] == "Skin"
    assert data["breakdowns"]["category"][0]["contribution_percent"] == pytest.approx(180 / 230)
    assert data["breakdowns"]["category"][0]["profit"] == pytest.approx(120)
    assert client.get(f"/api/analytics/{dataset_id}/timeseries?granularity=weekly&start_date=2025-01-03&end_date=2025-01-04").json()["granularity"] == "weekly"
    assert client.get(f"/api/analytics/{dataset_id}/breakdowns?start_date=2025-01-03&end_date=2025-01-04").status_code == 200
    assert client.get(f"/api/analytics/{dataset_id}/products?sort_by=profit").json()["sort_by"] == "profit"
    assert client.get(f"/api/analytics/{dataset_id}/filters").json()["record_count"] == 6
    assert client.get(f"/api/analytics/{dataset_id}/dashboard?start_date=2025-02-01&end_date=2025-01-01").status_code == 422

    included = client.get(f"/api/analytics/{dataset_id}/summary?include_duplicates=true").json()
    assert included["summary"]["total_revenue"] == pytest.approx(350)
    assert included["summary"]["excluded_duplicate_rows"] == 0

    filtered = client.get(f"/api/analytics/{dataset_id}/dashboard?category=Cleanser&region=South").json()
    assert filtered["summary"]["total_revenue"] == pytest.approx(50)
    assert filtered["summary"]["gross_profit"] == pytest.approx(30)


def test_optional_columns_unknown_cost_basis_and_explicit_setting(analytics_client):
    client = analytics_client
    content = _sales_csv(["2025-02-01,Serum,2,50"],
                         "Order Date,Product Name,Quantity,Unit Price")
    dataset = _import(client, "minimal.csv", content)
    response = client.get(f"/api/analytics/{dataset['id']}/dashboard")
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["total_revenue"] == pytest.approx(100)
    assert summary["total_orders"] == 1
    assert "record count" in summary["order_count_label"]
    assert summary["unique_customers"] is None
    assert summary["total_cost"] is None and summary["gross_profit"] is None

    blank_ids = _import(client, "blank-identifiers.csv", _sales_csv(
        [",2025-02-02,Serum,2,50,"],
        "Order ID,Order Date,Product Name,Quantity,Unit Price,Customer ID",
    ))
    blank_summary = client.get(f"/api/analytics/{blank_ids['id']}/dashboard").json()["summary"]
    assert blank_summary["total_orders"] == 1
    assert "record count" in blank_summary["order_count_label"]
    assert blank_summary["unique_customers"] is None
    assert "no non-empty customer ids" in blank_summary["unique_customers_explanation"].casefold()

    ambiguous = _import(client, "ambiguous-cost.csv", _sales_csv(
        ["O-4,2025-02-02,Toner,Toner,2,80,160,25,C-4,East"],
        "Order ID,Order Date,Product Name,Product Category,Quantity,Unit Price,Revenue,Cost,Customer ID,Region",
    ))
    before = client.get(f"/api/analytics/{ambiguous['id']}/dashboard").json()
    assert before["summary"]["total_cost"] is None
    settings = client.patch(f"/api/analytics/{ambiguous['id']}/settings", json={"cost_basis": "unit", "currency_code": "INR"})
    assert settings.status_code == 200
    after = client.get(f"/api/analytics/{ambiguous['id']}/dashboard").json()
    assert after["summary"]["total_cost"] == pytest.approx(50)
    assert after["summary"]["gross_profit"] == pytest.approx(110)
    assert client.get(f"/api/analytics/{ambiguous['id']}/settings").json()["currency_code"] == "INR"


def test_zero_revenue_margin_is_null_and_dataset_isolation(analytics_client):
    client = analytics_client
    first = _import(client, "zero.csv", _sales_csv(["O-0,2025-03-01,Zero Product,Zero,1,0,0,0,C-0,West"]))
    second = _import(client, "other.csv", _sales_csv(["O-9,2025-03-01,Other,Other,1,999,999,100,C-9,West"]))
    first_result = client.get(f"/api/analytics/{first['id']}/dashboard").json()
    assert first_result["summary"]["total_revenue"] == 0
    assert first_result["summary"]["profit_margin"] is None
    assert first_result["summary"]["gross_profit"] == 0
    assert first_result["summary"]["total_orders"] == 1
    empty_window = client.get(f"/api/analytics/{first['id']}/dashboard?start_date=2025-03-02").json()["summary"]
    assert empty_window["row_count"] == 0
    assert empty_window["total_cost"] is None and empty_window["gross_profit"] is None
    assert "No valid rows" in empty_window["profit_explanation"]
    second_result = client.get(f"/api/analytics/{second['id']}/dashboard").json()
    assert second_result["summary"]["total_revenue"] == 999
    assert client.get("/api/analytics/not-a-dataset/dashboard").status_code == 404


def test_5000_row_sample_import_and_analytics_are_isolated(analytics_client):
    client = analytics_client
    csv_path = Path(__file__).parents[2] / "sample_data" / "synthetic_indian_skincare_sales.csv"
    content = csv_path.read_bytes()
    dataset = _import(client, csv_path.name, content)
    result = client.get(f"/api/analytics/{dataset['id']}/dashboard?granularity=monthly")
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["data_quality"]["total_rows"] == 5000
    assert payload["summary"]["row_count"] == 5000
    assert payload["summary"]["total_revenue"] > 0
    assert payload["summary"]["total_cost"] > 0
    assert len(payload["breakdowns"]["category"]) == 5
    assert payload["timeseries"]["items"]
    assert payload["cost_basis"] == "unit"

    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        expected_revenue = sum((Decimal(row["Revenue"]) for row in reader), Decimal("0"))
    assert payload["summary"]["total_revenue"] == pytest.approx(float(expected_revenue), rel=1e-9)
