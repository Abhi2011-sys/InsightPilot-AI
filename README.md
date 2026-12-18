# InsightPilot AI

**Local-first e-commerce business intelligence dashboard**

InsightPilot AI helps small e-commerce teams turn exported sales CSVs into a reviewable, dataset-scoped view of revenue, cost, profit, orders, products, categories, regions, and time trends. It addresses a practical gap: sales exports often use inconsistent column names and contain missing, malformed, or duplicated rows, while basic spreadsheet summaries can hide those data-quality limits.

The current MVP imports and validates CSV data, preserves source rows, and calculates deterministic analytics locally. The product name does not imply that AI features are implemented: AI analysis, forecasting, and anomaly detection are planned work.

## Project status

| Area | Status |
| --- | --- |
| Milestone 1 — Project foundation and local SQLite setup | Complete |
| Milestone 2 — CSV import, mapping, validation and dataset browsing | Complete |
| Milestone 3 — Interactive analytics dashboard and deterministic metrics | Complete |
| Milestone 4 — Explainable business insights | Complete: deterministic rules, grouped priority UI, product comparison and responsive dashboard |
| Milestone 5 — Optional AI Analyst | Planned; not implemented |
| Later milestones — Forecasting, anomaly detection and report exports | Planned; not implemented |

## Implemented features

- Upload CSVs by drag and drop or file picker; the backend checks size, actual content, encoding, delimiter and CSV structure.
- Detect common commerce columns and review or change mappings before import.
- Report missing values, invalid dates and numbers, inconsistent formats and exact duplicate rows. Rows are retained for review; invalid rows are excluded from analytics and counted.
- Store independent datasets and normalized records in SQLite. Dataset operations are scoped by dataset ID.
- Generate deterministic backend insights with supporting values, configurable rule thresholds, explanations, actions, and data limitations. Review recommendations on the Business Insights page; no external AI API is required.
- Review a deterministic executive summary, priority-grouped insights and a product comparison table. The default view shows the five highest-ranked opportunities while retaining all risks and warnings; users can expand to all insights.
- Review datasets and paginated source records in the Datasets page.
- Explore revenue, cost, gross profit, margin, order count, units, average order value and unique customers in the Overview dashboard.
- Filter dashboard metrics and charts by dataset, date range, category, product and region. Choose whether to include flagged exact duplicates.
- View daily, weekly and monthly trends, category and regional breakdowns, contribution share, and top/bottom product tables.
- Set a per-dataset display currency label and, when a source cost column is ambiguous, confirm whether it represents unit or total cost. Currency selection does not convert values.
- Use a collapsible, responsive dark dashboard shell. Overview, Datasets, and Business Insights are functional; future modules are marked “Coming soon.”

## Technology and architecture

- **Frontend:** Next.js 15 App Router, React 19, TypeScript, Recharts and the repository’s global CSS styling.
- **Backend:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy and Pandas for CSV parsing and reusable data-quality checks.
- **Storage:** SQLite with dataset-scoped dataset, record and settings tables.
- **Calculations:** Python Decimal arithmetic over validated records, parsing mapped original numeric cells when available so SQLite Float normalization does not discard source decimal precision. NumPy is present in backend requirements but is not used by current analytics calculations.
- **AI configuration:** optional settings exist and AI is disabled by default. No provider calls or AI-generated business insights are implemented.

The current scaffold does not include Tailwind CSS; the responsive interface uses the existing global CSS stylesheet.

The frontend calls FastAPI JSON and multipart APIs. FastAPI routes delegate CSV work to import and validation services, analytics and insight work to deterministic backend services, and persistence to SQLAlchemy models backed by SQLite. Insight generation consumes a shared Decimal-preserving analytics snapshot; the established dashboard response remains compatible. CSV source values remain available alongside normalized fields and row-level quality issues.

![InsightPilot AI implemented architecture and planned extensions](docs/architecture.svg)

See [the API reference](docs/API.md) for endpoint details.

## Quick start on Windows PowerShell

Requirements: Python 3.11+, Node.js 20+ and npm.

From the repository root, copy the examples:

    Copy-Item .env.example .env
    Copy-Item .env.example frontend\.env.local

The sample configuration uses the local API at http://localhost:8000, the web app origin at http://localhost:3000, a 50 MB upload cap, and a local SQLite database at data/insightpilot.db. Optional AI settings are blank/disabled. Do not put real secrets in committed files.

### Start the backend

In a PowerShell terminal:

    cd backend
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements-dev.txt
    uvicorn app.main:app --reload

The API is at http://localhost:8000. Health check: http://localhost:8000/api/health. Interactive API documentation: http://localhost:8000/docs.

### Start the frontend

In a second PowerShell terminal:

    cd frontend
    npm ci
    npm run dev

Open the dashboard at http://localhost:3000 and the import/dataset workspace at http://localhost:3000/datasets. The frontend npm cache is configured by a relative path in frontend/.npmrc and resolves to the repository’s .npm-cache directory.

For a production build and local serving:

    npm run build
    npm start

### Run checks

From the backend directory:

    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
    python -m pytest -q -p no:cacheprovider --basetemp=../.pytest-run-temp

From the frontend directory:

    npm run build
    npx tsc --noEmit
    npm run lint
    npm run test:ui-logic

## Synthetic sample dataset

The repository includes sample_data/synthetic_indian_skincare_sales.csv: 5,000 reproducible fictional line items across sunscreen, serum, moisturizer, facewash and toner. Rows are clearly labeled synthetic. The sample contains order dates, products, categories, quantities, unit prices, line revenue after discount, per-unit costs, discounts, fictional customer IDs, Indian regions and sales channels.

To regenerate it:

    python sample_data\generate_synthetic_sales.py

The sample’s amount values are INR by design, but the application does not infer a dataset’s currency. Select INR in the dashboard if you want that display label.

## API overview

All paths below are relative to http://localhost:8000/api.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /health | API health check |
| GET | /imports/settings | Configured upload limit |
| POST | /imports/preview | Parse, map and validate a CSV without saving it |
| POST | /imports/validate | Revalidate a CSV using a submitted mapping |
| POST | /datasets/import | Transactionally import a dataset |
| GET | /datasets | List independent datasets |
| GET | /datasets/{dataset_id} | Get dataset metadata and quality summary |
| GET | /datasets/{dataset_id}/records | Get paginated, dataset-scoped normalized and raw records |
| DELETE | /datasets/{dataset_id} | Delete one dataset and its records |
| GET | /analytics/{dataset_id}/dashboard | Unified filtered KPIs, comparisons, trends and breakdowns |
| GET | /analytics/{dataset_id}/summary | KPI summary and previous-period comparison |
| GET | /analytics/{dataset_id}/timeseries | Daily, weekly or monthly revenue, cost, profit, order and quantity series |
| GET | /analytics/{dataset_id}/breakdowns | Category, region and product performance |
| GET | /analytics/{dataset_id}/products | Top and bottom product performance |
| GET | /analytics/{dataset_id}/insights | Deterministic filtered business insights with evidence and suppression reasons |
| GET | /analytics/{dataset_id}/filters | Dataset-specific filter choices and date range |
| GET/PATCH | /analytics/{dataset_id}/settings | Read or save display currency and confirmed cost basis |

Analytics endpoints accept optional start_date, end_date, category, product, region and include_duplicates filters. The dashboard endpoint also accepts granularity=daily, weekly or monthly. See [docs/API.md](docs/API.md) for details.

Insight thresholds are configured through the `INSIGHT_*` variables shown in `.env.example`. Defaults are business heuristics, not universal benchmarks. The endpoint preserves Decimal precision in its financial calculations and response serialization, applies dataset currency as a display label only, and suppresses rules when comparison periods, costs, order IDs, denominators, or sample counts are insufficient. See [docs/API.md](docs/API.md) for exact boundaries, formulas, and the complete response contract.

## Analytics definitions and safeguards

- **Revenue:** use mapped source revenue when valid. Otherwise derive quantity times unit price for that line. Derived revenue is calculated for analytics only and never overwrites source data.
- **Cost:** multiply a clearly named unit-cost field by quantity. Use a clearly named line/total-cost field as stored. Ambiguous cost fields remain unavailable until the user confirms a basis. If cost is missing for any included row, aggregate cost, profit and margin are withheld rather than treating missing cost as zero.
- **Gross profit:** total revenue minus total cost.
- **Profit margin:** total gross profit divided by total revenue, not an average of row margins. It is null when required values are unavailable or total revenue is zero.
- **Orders:** count distinct non-empty order IDs where available. If no usable IDs exist, label the measure as a record count. Average order value divides revenue by that order/record count.
- **Unique customers:** count distinct non-empty customer IDs; return null with an explanation when usable IDs are absent.
- **Data quality:** exclude error-severity rows and disclose the count. Exclude exact full-row duplicates by default; the dashboard has a labeled include option. Repeated order IDs alone are never considered duplicates.
- **Dates and filters:** apply global date and dimension filters consistently. Without explicit date constraints, valid rows without dates can contribute to KPIs but not time series. Previous-period comparisons use the immediately preceding window of the same duration and dimension filters.
- **Currency and refunds:** do not infer or convert currency. Currency is a display label only. Preserve negative source revenue as signed revenue; do not infer refund classification.
- **Rounding:** aggregate with Decimal arithmetic and format values only for display.
- **Insight display:** financial API values remain exact decimal strings. The UI rounds currency, percentages and percentage-point changes to two decimals using decimal-safe string rounding; counts display as whole numbers. Product opportunities rank by exact gross profit, revenue, gross margin, then stable title and ID tie-breaks. A high gross margin alone is not evidence of demand or growth.

## Dashboard screenshots

### Existing Overview capture

![Overview dashboard](docs/screenshots/dashboard.png)

### Business Insights capture

![Business Insights using the synthetic 5,000-row skincare dataset](docs/screenshots/business-insights.png)

The 390-pixel mobile viewport keeps the filter panel and summary cards within the viewport without horizontal overflow:

![Business Insights mobile layout](docs/screenshots/business-insights-mobile.png)

## Development roadmap

The following work is planned and is not part of the current implementation:

1. **Milestone 5 — Optional AI Analyst:** opt-in, cost-aware analysis that sends only necessary dataset context and works when AI is disabled.
2. **Milestone 6 — Forecasting and anomaly detection:** evaluate validated, date-complete history and disclose model limits.
3. **Milestone 7 — Reports and delivery:** exportable summaries, usability refinement and deployment hardening.

Authentication, multi-user access, hosted deployment and currency conversion also remain future work. The current MVP is intended for local development and demonstration.

## Verification record

Verified on 18 December 2026 (Milestone 4 Phase C):

- Backend: 28 tests passed, including the original foundation and analytics tests, deterministic insight rules, API filters and exclusions, source-cell Decimal precision checks, and insight generation against the 5,000-row sample in an isolated SQLite database. On this Windows setup, pytest's cache provider is disabled because it stalls creating its cache under the application's redirected `.tmp` directory.
- Frontend: TypeScript validation, source lint, and Next.js production build verified for the Business Insights page and Overview summary.
- Live integration: production Overview, Datasets, and Business Insights routes returned HTTP 200; API health returned `ok`. Imported the 5,000-row synthetic sample into an isolated temporary SQLite database and received 20 opportunity insights (0 high, 0 warning). A second two-row fixture returned zero insights, exercising the no-material-insights data case. Dataset isolation and combined date/category/region/duplicate filters were checked against both dashboard and insights APIs; applied filters and included-row totals matched.
- Financial display: verified exact decimal string formatting for INR, percentage ratios, and percentage-point changes without JavaScript floating-point conversion. Captured [Business Insights](docs/screenshots/business-insights.png) using the synthetic sample; no existing user dataset was modified.
- Existing sample workflow: previewed and imported 5,000 synthetic rows, then retrieved dashboard, summary, time-series, breakdown and product analytics from the API. Phase A also verifies repeatable insight responses from the same 5,000-row sample.
- Sensitive-file audit: no API-key, credential, private-key or email patterns found in commit-eligible project files. Local databases, environments, dependencies, caches and temporary files are ignored.
- UI coverage: desktop and 390-pixel mobile screenshots confirm the populated view and no mobile horizontal overflow. There is no frontend browser-test framework in the repository, so loading and API-error states have no automated component-level assertions yet.

The isolated demo database and local verification servers were stopped after the screenshot was captured. The screenshot is a committed-ready project artifact; no changes were committed or pushed.
