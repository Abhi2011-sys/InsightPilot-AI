"""CSV parsing, column detection, mapping and normalized row preparation."""

import csv
from dataclasses import dataclass
from io import StringIO
import json
from pathlib import PurePath
import re
from typing import Any

import pandas as pd

from app.core.config import settings
from app.core.data_quality import QualityIssue, parse_numeric, validate_sales_dataframe


ALIASES = {
    "order_id": ("order id", "order number", "order no", "order name", "name", "orderid"),
    "order_date": ("order date", "created at", "processed at", "purchase date", "date", "timestamp"),
    "product_name": ("product name", "lineitem name", "line item name", "item name", "product title", "title", "product", "item"),
    "product_category": ("product category", "category", "product type", "type", "item category"),
    "quantity": ("quantity", "lineitem quantity", "line item quantity", "qty", "units"),
    "unit_price": ("unit price", "lineitem price", "line item price", "price per item", "item price", "unitprice", "price"),
    "revenue": ("revenue", "lineitem total", "line item total", "line total", "total price", "order total", "total sales", "net sales", "gross sales", "total"),
    "unit_cost": ("unit cost", "cost per item", "purchase cost", "cost", "cogs", "unitcost"),
    "discount": ("discount", "discount amount", "total discount", "discounts", "discount allocation"),
    "customer_id": ("customer id", "customerid", "buyer id", "client id"),
    "region": ("region", "shipping province", "billing province", "shipping city", "city", "province", "state", "country", "market"),
    "sales_channel": ("sales channel", "channel", "source", "source name", "order source", "saleschannel", "platform"),
}
ALIASES_NORMALIZED = {
    field: {re.sub(r"[^a-z0-9]", "", alias.casefold()) for alias in aliases}
    for field, aliases in ALIASES.items()
}
FIELDS = tuple(ALIASES.keys())


class CsvInputError(ValueError):
    """Actionable error for files that exceed limits or are not valid CSV."""


class CsvTooLargeError(CsvInputError):
    """Upload exceeded the configured maximum size."""


@dataclass(frozen=True)
class ParsedCsv:
    frame: pd.DataFrame
    filename: str
    delimiter: str
    encoding: str


def parse_csv_bytes(filename: str, content: bytes) -> ParsedCsv:
    limit = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > limit:
        raise CsvTooLargeError(f"File exceeds the {settings.max_upload_size_mb} MB upload limit.")
    if not content or not content.strip():
        raise CsvInputError("The uploaded file is empty.")
    if b"\x00" in content or content.startswith((b"%PDF", b"PK\x03\x04", b"\x89PNG")):
        raise CsvInputError("File contents are not a text CSV. Select a CSV export and try again.")

    try:
        text = content.decode("utf-8-sig")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        try:
            text = content.decode("cp1252")
            encoding = "cp1252"
        except UnicodeDecodeError as error:
            raise CsvInputError("CSV text encoding is not supported; save it as UTF-8 and retry.") from error

    try:
        dialect = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    try:
        reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
        headers = next(reader, [])
        if not headers or len(headers) < 2:
            raise CsvInputError("The file does not contain a structured CSV header with multiple columns.")
        headers = [str(value) for value in headers]
        for line, row in enumerate(reader, start=2):
            if len(row) != len(headers):
                raise CsvInputError(
                    f"CSV row {line} has {len(row)} fields; the header has {len(headers)}. "
                    "Check for unescaped commas or missing values."
                )
    except csv.Error as error:
        raise CsvInputError(f"CSV structure is malformed: {error}.") from error
    if any(not header.strip() for header in headers):
        raise CsvInputError("CSV headers cannot be blank.")
    if len({header.strip().casefold() for header in headers}) != len(headers):
        raise CsvInputError("The CSV contains duplicate column headers. Rename the duplicates and retry.")
    try:
        frame = pd.read_csv(
            StringIO(text), sep=delimiter, dtype=str, keep_default_na=False,
            na_filter=False, engine="python", on_bad_lines="error", skip_blank_lines=False,
        )
    except (pd.errors.ParserError, UnicodeError, ValueError) as error:
        raise CsvInputError(f"Could not read this CSV: {error}") from error
    frame.columns = headers
    filename = PurePath(filename.replace("\\", "/")).name or "upload.csv"
    return ParsedCsv(frame, filename[:255], delimiter, encoding)


def detect_mapping(columns: list[str]) -> dict[str, str | None]:
    """Suggest mappings deterministically from common commerce header aliases."""
    normalized = {column: re.sub(r"[^a-z0-9]", "", column.casefold()) for column in columns}
    result: dict[str, str | None] = {}
    claimed: set[str] = set()
    for field, aliases in ALIASES_NORMALIZED.items():
        exact = [column for column, header in normalized.items()
                 if header in aliases and column not in claimed]
        fuzzy = [column for column, header in normalized.items()
                 if column not in claimed and any(alias in header for alias in aliases if len(alias) >= 6)]
        match = (exact or fuzzy or [None])[0]
        result[field] = match
        if match:
            claimed.add(match)
    return result


def mapped_fields(mapping: dict[str, str | None]) -> dict[str, str | None]:
    return {field: mapping.get(field) for field in FIELDS}


def required_mapping_errors(frame: pd.DataFrame, mapping: dict[str, str | None]) -> list[QualityIssue]:
    return [issue for issue in validate_sales_dataframe(frame, mapping)
            if issue.code == "missing_column"]


def validation_issues(frame: pd.DataFrame, mapping: dict[str, str | None]) -> list[QualityIssue]:
    return validate_sales_dataframe(frame, mapping)


def prepare_records(
    frame: pd.DataFrame,
    mapping: dict[str, str | None],
    issues: list[QualityIssue],
) -> list[dict[str, Any]]:
    """Normalize values for querying while preserving every original CSV cell."""
    row_issues: dict[int, list[dict]] = {}
    for issue in issues:
        for row_number in issue.rows:
            row_issues.setdefault(row_number, []).append(issue.to_dict())
    parsed_dates: dict[int, str | None] = {}
    date_column = mapping.get("order_date")
    if date_column and date_column in frame.columns:
        dates = pd.to_datetime(frame[date_column], errors="coerce", format="mixed", dayfirst=True)
        parsed_dates = {i: None if pd.isna(value) else value.isoformat()
                        for i, value in enumerate(dates)}

    records: list[dict[str, Any]] = []
    for index, row in frame.iterrows():
        line_number = int(index) + 2
        record: dict[str, Any] = {
            "row_number": line_number,
            "order_id": _cell(row, mapping.get("order_id")),
            "order_date": parsed_dates.get(int(index)),
            "product_name": _cell(row, mapping.get("product_name")),
            "product_category": _cell(row, mapping.get("product_category")),
            "quantity": parse_numeric(_cell(row, mapping.get("quantity"))),
            "unit_price": parse_numeric(_cell(row, mapping.get("unit_price"))),
            "revenue": parse_numeric(_cell(row, mapping.get("revenue"))),
            "unit_cost": parse_numeric(_cell(row, mapping.get("unit_cost"))),
            "discount": parse_numeric(_cell(row, mapping.get("discount"))),
            "customer_id": _cell(row, mapping.get("customer_id")),
            "region": _cell(row, mapping.get("region")),
            "sales_channel": _cell(row, mapping.get("sales_channel")),
            "raw_data_json": json.dumps({str(k): str(v) for k, v in row.items()}, ensure_ascii=False),
            "row_errors_json": json.dumps(row_issues.get(line_number, []), ensure_ascii=False),
        }
        records.append(record)
    return records


def _cell(row: pd.Series, source: str | None) -> str | None:
    if source is None or source not in row.index:
        return None
    value = str(row[source])
    return value if value.strip() else None
