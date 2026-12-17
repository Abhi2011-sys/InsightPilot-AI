"""Dataset serialization helpers shared by the route layer."""

import json

from app.core.models import Dataset, SalesRecord
from app.core.data_quality import summarize_quality_issues


def serialize_dataset(dataset: Dataset) -> dict:
    validation_summary = json.loads(dataset.validation_json)
    return {
        "id": dataset.id,
        "filename": dataset.filename,
        "uploaded_at": dataset.uploaded_at,
        "record_count": dataset.record_count,
        "validation_status": dataset.validation_status,
        "mapping": json.loads(dataset.mapping_json),
        "validation_summary": validation_summary,
        "quality_summary": summarize_quality_issues(validation_summary, dataset.record_count),
    }


def serialize_record(record: SalesRecord) -> dict:
    return {
        "id": record.id,
        "dataset_id": record.dataset_id,
        "row_number": record.row_number,
        "order_id": record.order_id,
        "order_date": record.order_date,
        "product_name": record.product_name,
        "product_category": record.product_category,
        "quantity": record.quantity,
        "unit_price": record.unit_price,
        "revenue": record.revenue,
        "unit_cost": record.unit_cost,
        "discount": record.discount,
        "customer_id": record.customer_id,
        "region": record.region,
        "sales_channel": record.sales_channel,
        "raw_data": json.loads(record.raw_data_json),
        "row_errors": json.loads(record.row_errors_json),
    }
