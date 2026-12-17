# API reference: imports, datasets and analytics

Base URL: `http://localhost:8000/api`. The FastAPI OpenAPI schema and interactive client are also available at `/openapi.json` and `/docs`.

## Import flow

### `GET /imports/settings`

Returns the configured upload cap, for example `{"max_file_size_mb":50}`.

### `POST /imports/preview`

Multipart form with `file`. Checks the actual text and CSV structure, infers common e-commerce headers, and returns source headers, an automatic mapping, validation summary, issues, and up to 10 unchanged sample rows. It does not persist data.

Example:

```powershell
curl.exe -F "file=@sales.csv" http://localhost:8000/api/imports/preview
```

### `POST /imports/validate`

Multipart form with `file` and `mapping` (JSON object keyed by canonical field name). Re-runs quality checks after manual mapping changes. Canonical keys are `order_id`, `order_date`, `product_name`, `product_category`, `quantity`, `unit_price`, `revenue`, `unit_cost`, `discount`, `customer_id`, `region`, `sales_channel`. Required mappings are order date, product name, quantity, and unit price. Revenue is optional and uses the source value only; the import does not infer it.

### `POST /datasets/import`

Multipart form with `file` and `mapping`, returns **201** and the created dataset. The full import is one SQLite transaction. Source rows are retained in `raw_data`; parsed fields, source row numbers, and row-level validation issues are stored separately. Data issues set `validation_status` to `invalid` or `warnings`; no rows are silently discarded. A required field that has no mapping and an empty file are rejected. Malformed CSV is **400**, mapping errors are **422**, and files over the configured limit are **413**. Preview and validation responses include `summary.valid_rows`, `summary.rejected_rows`, `summary.missing_value_count`, and `summary.duplicate_rows`.

## Analytics and dataset preferences

Analytics endpoints are dataset-scoped. Every analytics response identifies its `dataset_id`; unknown IDs return 404. The dashboard frontend uses `GET /analytics/{dataset_id}/dashboard`, which returns the KPI summary, previous-period comparisons, trend series, category/region/product breakdowns, top and bottom products, and excluded-row counts under one consistent filter set.

Shared optional query parameters are `start_date`, `end_date` (ISO `YYYY-MM-DD`), `category`, `product`, `region`, and `include_duplicates` (default `false`). The dashboard endpoint also accepts `granularity=daily|weekly|monthly` (default `monthly`). `start_date` after `end_date` is rejected with 422. Exact full-row duplicates are excluded by default; repeated Order IDs remain separate line items. Rows with error-severity validation issues are always excluded and disclosed.

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/analytics/{dataset_id}/dashboard` | Unified filtered dashboard response with KPI summary, previous-period comparisons, time series, breakdowns, product rankings, and excluded-row counts. |
| `GET` | `/analytics/{dataset_id}/summary` | KPI values, explanations, excluded rows, and same-duration previous-period comparisons. |
| `GET` | `/analytics/{dataset_id}/timeseries?granularity=daily\|weekly\|monthly` | Revenue, cost, profit, order, and quantity series. |
| `GET` | `/analytics/{dataset_id}/breakdowns` | Revenue, cost, profit, contribution, units, and order metrics by category, region, and product. |
| `GET` | `/analytics/{dataset_id}/products?sort_by=revenue\|profit` | Top and bottom 10 products. |
| `GET` | `/analytics/{dataset_id}/filters` | Available categories, products, regions, valid date range, and source row count. |
| `GET` | `/analytics/{dataset_id}/settings` | Per-dataset display currency and optional cost-basis confirmation. |
| `PATCH` | `/analytics/{dataset_id}/settings` | Save `currency_code` (3-letter display code or `null`) and/or `cost_basis` (`unit`, `total`, or `null` to return to name-based detection). Currency is display-only and does not convert amounts. |

### Calculation rules

- Prefer a valid mapped source `Revenue`; otherwise derive a line value from validated quantity × unit price. Derived values are never written back over normalized source revenue or `raw_data`.
- `Unit Cost`/`cost per item` is multiplied by quantity. Clearly labeled line/total cost is used as stored. Ambiguous source names produce unavailable cost, profit, and margin until a dataset setting confirms `unit` or `total` basis. If any included line is missing usable cost, aggregate cost and profit are `null`, with an explanation and missing-cost count.
- Gross profit is total revenue − total cost; margin is total gross profit ÷ total revenue (not an average of row margins), and is `null` for zero revenue or unavailable inputs. Aggregations use deterministic decimal arithmetic; output is a JSON number and the UI formats it for display.
- Orders are distinct non-empty order IDs when available; when none are available, `total_orders` is explicitly labeled as a record count. Average order value is revenue divided by that denominator. `unique_customers` is `null` with an explanation when there are no usable customer IDs.
- Without date constraints, missing-date rows may contribute to KPIs but not trends. Date constraints exclude undated rows. Trend periods are calendar day, Monday-start week, or calendar month. Previous-period comparisons use the immediately preceding window of equal duration.
- Currency is not inferred. `currency_code` is an optional display label and no exchange-rate conversion occurs. Negative source revenue is retained as signed revenue (for example, a refund); refund treatment is not inferred beyond that signed amount.

The OpenAPI schema at `/openapi.json` includes typed response models for the dashboard, summaries, trends, breakdowns, product results, filter options, and settings.

## Dataset access

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/datasets` | List independent datasets and validation summaries. |
| `GET` | `/datasets/{dataset_id}` | Fetch one dataset, or 404. |
| `GET` | `/datasets/{dataset_id}/records?offset=0&limit=50` | Fetch only that dataset's rows. `limit` is 1–200. |
| `DELETE` | `/datasets/{dataset_id}` | Delete that dataset and cascade only to its rows; 204 on success. |

Record responses include normalized values and the original source row. Validation issue row numbers refer to CSV line numbers, including the header as line 1. Exact duplicate records are warnings and remain stored; matching order IDs alone are not considered duplicates.
