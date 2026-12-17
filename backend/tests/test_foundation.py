import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import main
from app.api.deps import get_db
from app.core.database import Base, enable_sqlite_foreign_keys
from app.core.config import settings
from app.core.data_quality import validate_dataframe


def test_health_check_initializes_persistent_sqlite(tmp_path, monkeypatch):
    database_file = tmp_path / "health-check.sqlite3"
    test_engine = create_engine(f"sqlite:///{database_file.as_posix()}")
    enable_sqlite_foreign_keys(test_engine)
    monkeypatch.setattr(main, "engine", test_engine)
    with TestClient(main.app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "insightpilot-api"}
    assert database_file.is_file()
    test_engine.dispose()


def test_data_quality_reports_missing_required_values():
    import pandas as pd
    frame = pd.DataFrame({"sku": ["A-1", None]})
    issues = validate_dataframe(frame, required_columns=["sku", "revenue"], non_null_columns=["sku"])
    assert [(issue.code, issue.column, issue.rows) for issue in issues] == [
        ("missing_column", "revenue", ()), ("missing_values", "sku", (3,)),
    ]


def test_manual_mapping_preview_validates_required_fields(client):
    response = client.post("/api/imports/preview", files={
        "file": ("sales.pdf", _valid_csv(), "application/pdf"),
    })
    assert response.status_code == 200
    assert response.json()["mapping"]["product_name"] == "Product Name"
    assert response.json()["mapping"]["revenue"] == "Revenue"
    assert response.json()["row_count"] == 2
    assert "duplicate_record" not in {issue["code"] for issue in response.json()["issues"]}
    assert response.json()["summary"]["valid_rows"] == 2
    assert response.json()["summary"]["rejected_rows"] == 0

    mapping = {"order_date": "Created at", "product_name": "Title", "quantity": "Qty", "unit_price": "Price"}
    checked = client.post("/api/imports/validate", data={"mapping": json.dumps(mapping)},
                          files={"file": ("custom.csv", _valid_csv("Created at,Title,Qty,Price\n2025-01-01,Toner,1,499\n"), "text/csv")})
    assert checked.status_code == 200
    assert checked.json()["summary"]["error_count"] == 0


def test_missing_required_mapping_is_reported_and_import_blocked(client):
    response = client.post("/api/imports/preview", files={"file": ("partial.csv", b"Name,Email\nA,B\n", "text/csv")})
    assert response.status_code == 200
    assert {i["code"] for i in response.json()["issues"]} == {"missing_column"}
    blocked = client.post("/api/datasets/import", data={"mapping": "{}"},
                          files={"file": ("partial.csv", b"Name,Email\nA,B\n", "text/csv")})
    assert blocked.status_code == 422
    assert "Map all required fields" in blocked.json()["detail"]["message"]


def test_malformed_csv_and_fake_csv_contents_are_rejected(client):
    malformed = _fixture("malformed.csv")
    response = client.post("/api/imports/preview", files={"file": ("broken.csv", malformed, "text/csv")})
    assert response.status_code == 400
    assert "row 3" in response.json()["detail"]
    not_csv = client.post("/api/imports/preview", files={"file": ("fake.csv", b"%PDF-1.7 binary", "text/csv")})
    assert not_csv.status_code == 400


def test_configured_file_size_limit_and_empty_dataset_are_reported(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_size_mb", 1)
    too_large = client.post("/api/imports/preview", files={
        "file": ("large.csv", b"a" * (1024 * 1024 + 1), "text/csv"),
    })
    assert too_large.status_code == 413

    monkeypatch.setattr(settings, "max_upload_size_mb", 50)
    empty_data = client.post("/api/imports/preview", files={
        "file": ("empty-data.csv", b"Order Date,Product Name,Quantity,Unit Price\n", "text/csv"),
    })
    assert empty_data.status_code == 200
    assert empty_data.json()["row_count"] == 0
    assert empty_data.json()["issues"][0]["code"] == "empty_dataset"


def test_duplicate_records_are_reported_but_all_rows_are_imported(client):
    content = _fixture("invalid_sales.csv")
    preview = client.post("/api/imports/preview", files={"file": ("dupes.csv", content, "text/csv")}).json()
    duplicate = next(issue for issue in preview["issues"] if issue["code"] == "duplicate_record")
    assert duplicate["rows"] == [2, 3]
    mapping = preview["mapping"]
    imported = client.post("/api/datasets/import", data={"mapping": json.dumps(mapping)},
                           files={"file": ("dupes.csv", content, "text/csv")})
    assert imported.status_code == 201
    assert imported.json()["record_count"] == 5
    records = client.get(f"/api/datasets/{imported.json()['id']}/records?limit=20").json()["items"]
    assert len(records) == 5
    assert records[0]["raw_data"]["Unit Price"] == "649.00"


def test_invalid_values_are_retained_and_explained_per_row(client):
    content = _fixture("invalid_sales.csv")
    preview = client.post("/api/imports/preview", files={"file": ("invalid.csv", content, "text/csv")}).json()
    codes = {issue["code"] for issue in preview["issues"]}
    assert {"invalid_date", "invalid_numeric", "invalid_quantity", "negative_price", "missing_values", "inconsistent_format"} <= codes
    assert preview["summary"]["rejected_rows"] == 3
    assert preview["summary"]["missing_value_count"] == 1
    assert preview["summary"]["duplicate_rows"] == 2
    imported = client.post("/api/datasets/import", data={"mapping": json.dumps(preview["mapping"])},
                           files={"file": ("invalid.csv", content, "text/csv")})
    assert imported.status_code == 201
    assert imported.json()["validation_status"] == "invalid"
    quality = client.get(f"/api/datasets/{imported.json()['id']}").json()["quality_summary"]
    assert quality["rejected_rows"] == 3 and quality["missing_value_count"] == 1
    assert quality["duplicate_rows"] == 2
    rows = client.get(f"/api/datasets/{imported.json()['id']}/records?limit=20").json()["items"]
    assert len(rows) == 5
    assert rows[2]["order_date"] is None
    assert rows[2]["unit_price"] is None
    assert rows[2]["raw_data"]["Unit Price"] == "not-money"
    assert rows[2]["row_errors"]


def test_datasets_are_isolated_paginated_and_deletable(client):
    first = _import(client, "first.csv", _valid_csv())
    second = _import(client, "second.csv", _valid_csv("Order ID,Order Date,Product Name,Quantity,Unit Price\nB-1,2025-02-01,Serum,2,899\n"))
    first_rows = client.get(f"/api/datasets/{first['id']}/records?limit=1").json()
    second_rows = client.get(f"/api/datasets/{second['id']}/records?limit=1").json()
    assert first_rows["total"] == 2 and len(first_rows["items"]) == 1
    assert second_rows["total"] == 1
    assert all(row["dataset_id"] == first["id"] for row in first_rows["items"])
    assert first_rows["items"][0]["revenue"] == 649
    assert second_rows["items"][0]["dataset_id"] == second["id"]
    assert len(client.get("/api/datasets").json()["items"]) == 2
    assert client.get(f"/api/datasets/{second['id']}").json()["id"] == second["id"]
    assert client.delete(f"/api/datasets/{first['id']}").status_code == 204
    assert client.get(f"/api/datasets/{first['id']}/records").status_code == 404
    assert client.get(f"/api/datasets/{second['id']}/records").json()["total"] == 1


def test_generated_synthetic_csv_has_five_thousand_auto_mapped_rows(client):
    content = (Path(__file__).parents[2] / "sample_data" / "synthetic_indian_skincare_sales.csv").read_bytes()
    response = client.post("/api/imports/preview", files={"file": ("synthetic.csv", content, "text/csv")})
    assert response.status_code == 200
    result = response.json()
    assert result["row_count"] == 5_000
    assert result["summary"]["error_count"] == 0
    assert {"order_date", "product_name", "quantity", "unit_price", "revenue", "unit_cost", "discount"} <= {
        field for field, column in result["mapping"].items() if column
    }


def test_database_import_survives_session_and_client_restart(tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.core.models import Dataset, SalesRecord

    db_file = tmp_path / "persistent-import.sqlite3"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(main, "engine", engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    def override_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()
    main.app.dependency_overrides[get_db] = override_db
    mapping = {"order_id": "Order ID", "order_date": "Order Date", "product_name": "Product Name",
               "product_category": None, "quantity": "Quantity", "unit_price": "Unit Price",
               "unit_cost": None, "discount": None, "customer_id": None, "region": None, "sales_channel": None}
    with TestClient(main.app) as client:
        created = client.post("/api/datasets/import", data={"mapping": json.dumps(mapping)},
                              files={"file": ("persistent.csv", _valid_csv(), "text/csv")})
        assert created.status_code == 201
        dataset_id = created.json()["id"]
    main.app.dependency_overrides.clear()
    with factory() as session:
        assert session.get(Dataset, dataset_id).record_count == 2
        assert session.query(SalesRecord).filter_by(dataset_id=dataset_id).count() == 2
    assert db_file.is_file()
    engine.dispose()


def _import(client, filename, content):
    preview = client.post("/api/imports/preview", files={"file": (filename, content, "text/csv")}).json()
    response = client.post("/api/datasets/import", data={"mapping": json.dumps(preview["mapping"])},
                           files={"file": (filename, content, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def _fixture(name):
    return (Path(__file__).parent / "fixtures" / name).read_bytes()


def _valid_csv(text=None):
    return (text or "Order ID,Order Date,Product Name,Product Category,Quantity,Unit Price,Revenue,Unit Cost,Discount,Customer ID,Region,Sales Channel\n"
                      "A-1,2025-01-01,Sunscreen,Sunscreen,1,649,649,210,0,C-1,Maharashtra,Shopify\n"
                      "A-1,2025-01-01,Serum,Serum,2,899,1773,300,25,C-1,Maharashtra,Shopify\n").encode()


@pytest.fixture
def client(tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    test_engine = create_engine(f"sqlite:///{(tmp_path / 'api.sqlite3').as_posix()}")
    enable_sqlite_foreign_keys(test_engine)
    Base.metadata.create_all(test_engine)
    monkeypatch.setattr(main, "engine", test_engine)
    factory = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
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
    test_engine.dispose()
