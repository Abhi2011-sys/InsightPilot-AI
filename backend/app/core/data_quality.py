"""Reusable, non-destructive CSV sales data quality checks."""

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Iterable, Mapping

import pandas as pd


REQUIRED_FIELDS = ("order_date", "product_name", "quantity", "unit_price")
NUMERIC_FIELDS = ("quantity", "unit_price", "revenue", "unit_cost", "discount")
DATE_PATTERNS = {
    "iso": re.compile(r"^\d{4}-\d{2}-\d{2}"),
    "slash": re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}"),
    "dmy_dash": re.compile(r"^\d{1,2}-\d{1,2}-\d{2,4}"),
    "datetime": re.compile(r"[T ]\d{1,2}:\d{2}"),
}


@dataclass(frozen=True)
class QualityIssue:
    code: str
    message: str
    column: str | None = None
    rows: tuple[int, ...] = ()
    severity: str = "error"

    def to_dict(self) -> dict:
        result = asdict(self)
        result["rows"] = list(self.rows)
        result["count"] = len(self.rows) if self.rows else 1
        return result


def summarize_quality_issues(issues: Iterable[QualityIssue | dict], row_count: int) -> dict[str, int]:
    """Return stable row and issue counts for preview and persisted datasets."""
    items = [issue.to_dict() if isinstance(issue, QualityIssue) else issue for issue in issues]
    error_rows = {row for issue in items if issue.get("severity") == "error" for row in issue.get("rows", [])}
    if any(issue.get("code") == "missing_column" and issue.get("severity") == "error" for issue in items):
        error_rows.update(range(2, row_count + 2))
    missing_values = sum(len(issue.get("rows", [])) for issue in items
                         if issue.get("code") == "missing_values")
    duplicate_rows = {row for issue in items if issue.get("code") == "duplicate_record"
                      for row in issue.get("rows", [])}
    return {
        "error_count": sum(1 for issue in items if issue.get("severity") == "error"),
        "warning_count": sum(1 for issue in items if issue.get("severity") == "warning"),
        "issue_count": len(items),
        "valid_rows": max(0, row_count - len(error_rows)),
        "rejected_rows": len(error_rows),
        "missing_value_count": missing_values,
        "duplicate_rows": len(duplicate_rows),
    }


def validate_dataframe(
    frame: pd.DataFrame,
    *,
    required_columns: Iterable[str] = (),
    non_null_columns: Iterable[str] = (),
) -> list[QualityIssue]:
    """Basic dataframe shape, required column, and missing value validation."""
    issues: list[QualityIssue] = []
    if len(frame.index) == 0:
        issues.append(QualityIssue("empty_dataset", "The dataset has no data rows."))
    for column in required_columns:
        if column not in frame.columns:
            issues.append(QualityIssue(
                "missing_column", f"Required column '{column}' is missing.", column
            ))
    for column in non_null_columns:
        if column in frame.columns:
            rows = _missing_rows(frame[column])
            if rows:
                issues.append(QualityIssue(
                    "missing_values", f"'{column}' has {len(rows)} missing value(s).",
                    column, rows,
                ))
    return issues


def validate_sales_dataframe(
    frame: pd.DataFrame,
    mapping: Mapping[str, str | None],
) -> list[QualityIssue]:
    """Validate mapped sales columns without dropping or changing source rows.

    Row numbers in issues are CSV line numbers (header is line 1). Repeated order
    IDs are intentionally allowed; only identical complete records are duplicates.
    """
    issues: list[QualityIssue] = []
    if frame.empty:
        return [QualityIssue("empty_dataset", "The CSV contains no data rows.")]

    for field in REQUIRED_FIELDS:
        source = mapping.get(field)
        if not source or source not in frame.columns:
            issues.append(QualityIssue(
                "missing_column", f"Required field '{field}' is not mapped to a CSV column.", field
            ))

    mapped = {field: source for field, source in mapping.items()
              if source is not None and source in frame.columns}
    for field, source in mapped.items():
        missing = _missing_rows(frame[source])
        if missing:
            severity = "error" if field in REQUIRED_FIELDS else "warning"
            issues.append(QualityIssue(
                "missing_values", f"'{source}' has {len(missing)} missing value(s).",
                field, missing, severity,
            ))

    if len(frame.columns):
        duplicates = tuple(int(i) + 2 for i, duplicate in enumerate(
            frame.duplicated(keep=False).to_numpy()
        ) if duplicate)
        if duplicates:
            issues.append(QualityIssue(
                "duplicate_record",
                f"{len(duplicates)} rows match another complete record exactly; rows are retained.",
                None, duplicates, "warning",
            ))

    date_column = mapped.get("order_date")
    if date_column:
        date_values = frame[date_column].astype(str)
        parsed = pd.to_datetime(date_values, errors="coerce", format="mixed", dayfirst=True)
        bad_rows = tuple(int(i) + 2 for i, bad in enumerate(parsed.isna().to_numpy())
                         if bad and date_values.iloc[i].strip())
        if bad_rows:
            issues.append(QualityIssue(
                "invalid_date", f"'{date_column}' has {len(bad_rows)} invalid date value(s).",
                "order_date", bad_rows,
            ))
        patterns = set()
        for value in date_values:
            value = value.strip()
            if not value:
                continue
            matching = [name for name, regex in DATE_PATTERNS.items() if regex.search(value)]
            patterns.add(matching[0] if matching else "other")
        if len(patterns) > 1:
            issues.append(QualityIssue(
                "inconsistent_format", f"'{date_column}' contains mixed date formats.",
                "order_date", (), "warning",
            ))

    for field in NUMERIC_FIELDS:
        source = mapped.get(field)
        if not source:
            continue
        raw = frame[source].astype(str)
        parsed_values = [_parse_number(v) for v in raw]
        invalid_rows = tuple(i + 2 for i, (value, parsed) in enumerate(zip(raw, parsed_values))
                             if value.strip() and parsed is None)
        if invalid_rows:
            severity = "error" if field in REQUIRED_FIELDS else "warning"
            issues.append(QualityIssue(
                "invalid_numeric", f"'{source}' has {len(invalid_rows)} invalid numeric value(s).",
                field, invalid_rows, severity,
            ))
        if field == "quantity":
            invalid_qty = tuple(i + 2 for i, (value, number) in enumerate(zip(raw, parsed_values))
                                if value.strip() and number is not None
                                and (number <= 0 or not number.is_integer()))
            if invalid_qty:
                issues.append(QualityIssue(
                    "invalid_quantity", "Quantity must be a positive whole number.",
                    field, invalid_qty,
                ))
        if field in ("unit_price", "unit_cost"):
            negative = tuple(i + 2 for i, number in enumerate(parsed_values)
                             if number is not None and number < 0)
            if negative:
                issues.append(QualityIssue(
                    "negative_price", f"'{source}' contains negative price or cost values.",
                    field, negative,
                ))
        patterns = {_numeric_format(value) for value in raw if value.strip()}
        if len(patterns) > 1:
            issues.append(QualityIssue(
                "inconsistent_format", f"'{source}' contains mixed numeric formats.",
                field, (), "warning",
            ))
    return issues


def _missing_rows(series: pd.Series) -> tuple[int, ...]:
    return tuple(int(i) + 2 for i, value in enumerate(series)
                 if pd.isna(value) or not str(value).strip())


def parse_numeric(value: object) -> float | None:
    """Parse common e-commerce currency spellings; source text remains unchanged."""
    number = parse_decimal(value)
    if number is None:
        return None
    converted = float(number)
    return converted if math.isfinite(converted) else None


def parse_decimal(value: object) -> Decimal | None:
    """Parse supported numeric spellings without losing source precision."""
    text = str(value).strip().replace("−", "-")
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = re.sub(r"(?i)\b(?:INR|USD|Rs\.?|rupees?)\b|[₹$€£¥]", "", text).strip()
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        decimal_tail = text.rsplit(",", 1)[1]
        text = text.replace(",", ".") if len(decimal_tail) in (1, 2) else text.replace(",", "")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if negative:
        number = -number
    return number if number.is_finite() else None


def _parse_number(value: str) -> float | None:
    number = parse_decimal(value)
    if number is None:
        return None
    converted = float(number)
    return converted if math.isfinite(converted) else None


def _numeric_format(value: str) -> str:
    text = value.strip()
    currency = "currency" if re.search(r"[₹$€£¥]|\b(?:INR|USD|Rs)\b", text, re.I) else "plain"
    if "," in text and "." in text:
        separator = "comma_decimal" if text.rfind(",") > text.rfind(".") else "dot_decimal"
    elif "," in text:
        separator = "comma_only"
    elif "." in text:
        separator = "dot_decimal"
    else:
        separator = "integer"
    return f"{currency}:{separator}"
