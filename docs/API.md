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
| `GET` | `/analytics/{dataset_id}/insights` | Deterministic, explainable business rules, evidence, exclusions, and rule suppression reasons. |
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

### Explainable business insights

The web app's Business Insights page consumes this endpoint directly. Its dataset/date/dimension/duplicate filters are shared with Overview; category and severity list filters only narrow the returned insight cards and do not alter the backend request. Summary cards use the response's `insight_counts`, and the page displays suppression reasons and data limitations returned by the API.

`GET /analytics/{dataset_id}/insights` accepts the same `start_date`, `end_date`, `category`, `product`, `region`, and `include_duplicates` filters as the dashboard. It returns `dataset_id`, the display-only `currency_code`, `applied_filters`, `data_exclusions`, `insight_counts`, `suppression_reasons`, and a deterministic `insights` array. Each insight contains stable `insight_id` and `rule_id`, title, category, severity, typed supporting metrics, an optional equal-duration comparison period, observation count, `triggering_rule` (`threshold`, `operator`, `observed_value`, and a concise summary), explanation, recommended action, and data limitations. A null comparison period is used for non-comparative rules such as current product margin and data quality.

Financial values use Python `Decimal` through rule evaluation and are encoded as JSON decimal strings by Pydantic to preserve exact decimal precision. For mapped numeric fields, calculations parse the original preserved CSV cell with the reusable data-quality numeric parser; normalized SQLite Float values are a fallback for older or incomplete source rows. Counts remain JSON integers. `unit` identifies each metric's value; ratio percentages are represented from 0 to 1 (for example, `0.15` is 15%). `change_percent` is a relative ratio. For margin deterioration, `change` is expressed in percentage points and `change_unit` is `percentage_points` (for example, `-5` means a five-point decline); the trigger threshold and observed value are also expressed in percentage points. Currency values are not converted. The API returns only rules supported by the selected data. `suppression_reasons` explains rules omitted because their required comparison, denominator, columns, cost coverage, or observation counts are unavailable.

Insight thresholds are heuristics, configurable in the root `.env` file (see `.env.example`): revenue decline 10%, significant decline 25%, growth 15%, gross-profit decline 10%, margin deterioration 5 percentage points, low/high product margin 15%/40%, single/top-three product concentration 30%/60%, category decline 15%, regional growth 20%, AOV change 10%, data-quality warning rate 5%, minimum period observations 30, and minimum segment records 10. Percentage thresholds are ratios (for example `0.10` means 10%). A decline triggers at or below the negative threshold; growth and concentration trigger at or above their threshold; low/high margin use strict below/above boundaries; margin deterioration triggers at or below the negative percentage-point threshold. Values outside validated ranges or inconsistent low/high product-margin settings prevent application startup. These are configurable heuristics, not universal benchmarks.

Comparative rules require both periods to meet the minimum period observation count. Relative percentage changes are suppressed unless prior revenue/profit/AOV is positive; negative current net revenue also suppresses revenue and AOV percentage comparisons, while zero current revenue can represent a full decline from a positive baseline. Gross margin requires positive revenue in both periods, is calculated from aggregate gross profit divided by aggregate revenue, and its change is expressed in percentage points. Product/category/region rules require at least the configured number of records in each relevant period. AOV insights require every included row in both periods to have a usable order ID. Cost-dependent rules require an interpretable cost basis and complete cost values. Concentration is suppressed for non-positive total revenue, negative signed product revenue, or fewer than three sufficiently observed products. The data-quality rate triggers at or above its threshold and uses uniquely excluded rows plus included rows missing usable cost, divided by filtered included and excluded rows. With date filters, invalid/duplicate rows lacking a valid date are disclosed as unassigned date exclusions. No rule infers a cause, forecast, confidence score, or projected benefit. Invalid rows are excluded, and exact duplicate rows are excluded unless `include_duplicates=true`; repeated order IDs remain separate line items.

### Business Insights presentation

The frontend formats returned financial decimal strings without converting them to JavaScript numbers. Currency, percentage and percentage-point values display to two decimal places using decimal-safe half-up rounding; counts display as grouped whole numbers. Currency symbols and grouping follow the configured display currency when recognized; an unrecognized code is shown as a code prefix. This formatting changes presentation only—the API and backend calculations retain full decimal precision. Null values remain “Unavailable.”

The page groups insights by rule, category, severity and shared recommendation. It shows all high-priority insights and warnings, then the five highest-ranked opportunities by default; “Show all insights” reveals the remaining valid items. Product opportunities use exact supporting metrics already returned by the API and rank by gross profit, revenue, gross margin, then stable title and insight ID tie-breaks. Groups show a shared action once and retain each insight's own evidence, rule, and limitations. The product comparison table displays product revenue, gross profit, gross margin, and observation count from the response without recomputing financial totals. High gross margin is explicitly presented as a profitability observation; it does not establish demand or growth potential. No confidence score or projected impact is shown.

## Dataset access

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/datasets` | List independent datasets and validation summaries. |
| `GET` | `/datasets/{dataset_id}` | Fetch one dataset, or 404. |
| `GET` | `/datasets/{dataset_id}/records?offset=0&limit=50` | Fetch only that dataset's rows. `limit` is 1–200. |
| `DELETE` | `/datasets/{dataset_id}` | Delete that dataset and cascade only to its rows; 204 on success. |

Record responses include normalized values and the original source row. Validation issue row numbers refer to CSV line numbers, including the header as line 1. Exact duplicate records are warnings and remain stored; matching order IDs alone are not considered duplicates.
