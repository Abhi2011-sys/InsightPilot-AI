"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import tempfile

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import PROJECT_ROOT, settings
from app.core.database import Base, engine
from app.core import models as _models  # noqa: F401 - load table definitions before create_all
from app.api.routes.datasets import router as datasets_router
from app.api.routes.analytics import router as analytics_router


UPLOAD_TEMP_DIR = PROJECT_ROOT / ".tmp"
UPLOAD_TEMP_DIR.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(UPLOAD_TEMP_DIR)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize the configured local database on API startup."""
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.include_router(datasets_router, prefix="/api")
app.include_router(analytics_router, prefix="/api")


@app.middleware("http")
async def limit_import_request_size(request: Request, call_next):
    """Reject oversized upload requests before multipart parsing buffers the body."""
    upload_path = request.url.path in {"/api/imports/preview", "/api/imports/validate", "/api/datasets/import"}
    content_length = request.headers.get("content-length")
    if upload_path and content_length:
        try:
            request_bytes = int(content_length)
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
        maximum_request_bytes = settings.max_upload_size_mb * 1024 * 1024 + 1024 * 1024
        if request_bytes > maximum_request_bytes:
            return JSONResponse(status_code=413, content={
                "detail": f"File exceeds the {settings.max_upload_size_mb} MB upload limit."
            })
    return await call_next(request)


@app.get("/api/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Report API process health."""
    return {"status": "ok", "service": "insightpilot-api"}
