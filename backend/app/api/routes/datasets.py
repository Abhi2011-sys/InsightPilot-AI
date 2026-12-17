"""CSV preview/import and isolated dataset management endpoints."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import settings
from app.core.data_quality import REQUIRED_FIELDS, summarize_quality_issues
from app.core.models import Dataset, SalesRecord
from app.schemas.datasets import (
    CsvPreviewOut,
    DatasetListOut,
    DatasetOut,
    DatasetRecordsOut,
    ImportSettingsOut,
)
from app.services.csv_import import (
    CsvInputError,
    CsvTooLargeError,
    detect_mapping,
    mapped_fields,
    parse_csv_bytes,
    prepare_records,
    required_mapping_errors,
    validation_issues,
)
from app.services.datasets import serialize_dataset, serialize_record


router = APIRouter(tags=["datasets"])


@router.get("/imports/settings", tags=["imports"], response_model=ImportSettingsOut)
def import_settings() -> dict[str, int]:
    return {"max_file_size_mb": settings.max_upload_size_mb}


async def _read_csv(file: UploadFile):
    content = await file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    try:
        return parse_csv_bytes(file.filename or "upload.csv", content)
    except CsvTooLargeError as error:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(error)) from error
    except CsvInputError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    finally:
        await file.close()


@router.post("/imports/preview", response_model=CsvPreviewOut)
async def preview_csv(file: UploadFile = File(...)) -> dict:
    """Validate actual CSV contents and return suggested mappings and sample rows."""
    parsed = await _read_csv(file)
    mapping = mapped_fields(detect_mapping(list(parsed.frame.columns)))
    issues = validation_issues(parsed.frame, mapping)
    return {
        "filename": parsed.filename,
        "columns": list(parsed.frame.columns),
        "mapping": mapping,
        "required_fields": list(REQUIRED_FIELDS),
        "row_count": len(parsed.frame.index),
        "delimiter": "tab" if parsed.delimiter == "\t" else parsed.delimiter,
        "encoding": parsed.encoding,
        "summary": summarize_quality_issues(issues, len(parsed.frame.index)),
        "issues": [issue.to_dict() for issue in issues],
        "preview": parsed.frame.head(10).to_dict(orient="records"),
    }


@router.post("/imports/validate", response_model=CsvPreviewOut)
async def validate_csv(
    file: UploadFile = File(...),
    mapping_json: str = Form(..., alias="mapping"),
) -> dict:
    """Revalidate a preview using the user's current manual column mapping."""
    parsed = await _read_csv(file)
    try:
        submitted = json.loads(mapping_json)
    except (json.JSONDecodeError, TypeError) as error:
        raise HTTPException(status_code=422, detail="Column mapping must be valid JSON.") from error
    if not isinstance(submitted, dict):
        raise HTTPException(status_code=422, detail="Column mapping must be a JSON object.")
    unknown = set(submitted) - set(mapped_fields({}))
    if unknown:
        raise HTTPException(status_code=422, detail="Mapping contains unsupported fields.")
    mapping = mapped_fields(submitted)
    for field, source in mapping.items():
        if source is not None and not isinstance(source, str):
            raise HTTPException(status_code=422, detail=f"Mapping for '{field}' must be a column name or null.")
        if source is not None and source not in parsed.frame.columns:
            raise HTTPException(status_code=422, detail=f"Mapped column '{source}' does not exist in this CSV.")
    selected_sources = [source for source in mapping.values() if source is not None]
    if len(selected_sources) != len(set(selected_sources)):
        raise HTTPException(status_code=422, detail="Each CSV column can be mapped to only one field.")
    issues = validation_issues(parsed.frame, mapping)
    return {
        "filename": parsed.filename,
        "columns": list(parsed.frame.columns),
        "mapping": mapping,
        "required_fields": list(REQUIRED_FIELDS),
        "row_count": len(parsed.frame.index),
        "delimiter": "tab" if parsed.delimiter == "\t" else parsed.delimiter,
        "encoding": parsed.encoding,
        "summary": summarize_quality_issues(issues, len(parsed.frame.index)),
        "issues": [issue.to_dict() for issue in issues],
        "preview": parsed.frame.head(10).to_dict(orient="records"),
    }


@router.post("/datasets/import", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def import_csv(
    file: UploadFile = File(...),
    mapping_json: str = Form(..., alias="mapping"),
    db: Session = Depends(get_db),
) -> dict:
    """Atomically persist all source rows and their normalized mapped values."""
    parsed = await _read_csv(file)
    try:
        submitted_mapping = json.loads(mapping_json)
    except (json.JSONDecodeError, TypeError) as error:
        raise HTTPException(status_code=422, detail="Column mapping must be valid JSON.") from error
    if not isinstance(submitted_mapping, dict):
        raise HTTPException(status_code=422, detail="Column mapping must be a JSON object.")
    allowed_fields = set(mapped_fields({}).keys())
    unknown = set(submitted_mapping) - allowed_fields
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown mapping field(s): {', '.join(sorted(unknown))}.")
    mapping = mapped_fields(submitted_mapping)
    for field, source in mapping.items():
        if source is not None and not isinstance(source, str):
            raise HTTPException(status_code=422, detail=f"Mapping for '{field}' must be a column name or null.")
        if source is not None and source not in parsed.frame.columns:
            raise HTTPException(status_code=422, detail=f"Mapped column '{source}' does not exist in this CSV.")
    sources = [source for source in mapping.values() if source is not None]
    if len(sources) != len(set(sources)):
        raise HTTPException(status_code=422, detail="Each CSV column can be mapped to only one field.")

    issues = validation_issues(parsed.frame, mapping)
    missing_mapping = [issue for issue in required_mapping_errors(parsed.frame, mapping)]
    if missing_mapping:
        raise HTTPException(status_code=422, detail={
            "message": "Map all required fields before importing.",
            "issues": [issue.to_dict() for issue in missing_mapping],
        })
    if parsed.frame.empty:
        raise HTTPException(status_code=422, detail={
            "message": "An empty CSV cannot be imported.",
            "issues": [issue.to_dict() for issue in issues],
        })

    validation_status = (
        "invalid" if any(issue.severity == "error" for issue in issues)
        else "warnings" if issues else "valid"
    )
    dataset = Dataset(
        filename=parsed.filename,
        uploaded_at=datetime.now(timezone.utc),
        record_count=len(parsed.frame.index),
        validation_status=validation_status,
        mapping_json=json.dumps(mapping, ensure_ascii=False),
        validation_json=json.dumps([issue.to_dict() for issue in issues], ensure_ascii=False),
    )
    try:
        with db.begin():
            db.add(dataset)
            db.flush()
            records = [SalesRecord(dataset_id=dataset.id, **record)
                       for record in prepare_records(parsed.frame, mapping, issues)]
            db.add_all(records)
        db.refresh(dataset)
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(status_code=500, detail="Dataset import failed and was rolled back.") from error
    return serialize_dataset(dataset)


@router.get("/datasets", response_model=DatasetListOut)
def list_datasets(db: Session = Depends(get_db)) -> dict:
    datasets = db.scalars(select(Dataset).order_by(Dataset.uploaded_at.desc(), Dataset.id)).all()
    return {"items": [serialize_dataset(dataset) for dataset in datasets]}


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: str, db: Session = Depends(get_db)) -> dict:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    return serialize_dataset(dataset)


@router.get("/datasets/{dataset_id}/records", response_model=DatasetRecordsOut)
def list_dataset_records(
    dataset_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    if db.get(Dataset, dataset_id) is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    total = db.scalar(select(func.count()).select_from(SalesRecord).where(
        SalesRecord.dataset_id == dataset_id
    )) or 0
    records = db.scalars(
        select(SalesRecord).where(SalesRecord.dataset_id == dataset_id)
        .order_by(SalesRecord.row_number).offset(offset).limit(limit)
    ).all()
    return {
        "dataset_id": dataset_id, "total": total, "offset": offset, "limit": limit,
        "items": [serialize_record(record) for record in records],
    }


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(dataset_id: str, db: Session = Depends(get_db)) -> None:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset was not found.")
    try:
        db.delete(dataset)
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(status_code=500, detail="Dataset deletion failed.") from error
