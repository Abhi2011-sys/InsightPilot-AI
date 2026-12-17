# Project development rules

## Architecture
- Keep the Next.js frontend in `frontend/` and FastAPI backend in `backend/`.
- Keep routes thin; put validation, business rules, persistence, and integrations in their respective modules.
- Support multiple datasets. Dataset-scoped records and API operations must identify their dataset explicitly.
- Keep financial calculations deterministic and independent of AI or network services.
- Make recommendations explainable by returning supporting metrics and the rule or reasoning summary behind them.
- Keep AI optional. The application must work with AI disabled; minimize provider calls and send only necessary context.
- Reuse the backend data-quality module for ingestion checks. Return actionable errors rather than silently coercing invalid financial values.

## Quality and safety
- Use typed request/response models and clear API errors.
- Read configuration from environment variables. Never commit secrets, uploads, or local database files.
- Keep calculations explicit about currency, refunds, missing values, and rounding. Keep display formatting separate from stored numeric values.
- Add focused tests for new behavior and update setup documentation when commands or configuration change.
- Avoid dependencies without a clear need. Keep the MVP small and local-first.

## Workflow
- Run relevant checks for changes and report what was and was not verified.
- Do not commit or push unless the user explicitly asks.
