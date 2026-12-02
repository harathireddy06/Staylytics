"""FastAPI application entry point for HOT-04 Guest Complaint Root-Cause Intelligence."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import UPLOADS_DIR, get_settings
from app.routes import (
    ai_routes,
    auth_routes,
    complaint_routes,
    complaint_intelligence_routes,
    dashboard_routes,
    dna_routes,
    recovery_routes,
    rootcause_routes,
    tracking_routes,
)
from app.services.auth_service import seed_default_users
from app.services.complaint_service import seed_sample_complaints
from app.storage.storage_service import StorageError, get_storage_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize local JSON storage and seed sample data on first run."""
    storage = get_storage_service()
    storage.ensure_storage_files()
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    added = seed_sample_complaints(storage=storage, force=False)
    if added:
        logger.info("Seeded %d sample complaints into local JSON storage.", added)
    added_users = seed_default_users(storage=storage)
    if added_users:
        logger.info("Seeded %d demo user accounts into users.json.", added_users)
    yield


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Backend intelligence platform for hotel guest complaint intake, "
            "AI classification, automatic department routing, Complaint DNA semantic "
            "clustering, root-cause hypothesis generation, and service recovery simulation."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    application.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=jsonable_encoder(
                {
                    "error": "Validation Error",
                    "detail": exc.errors(),
                    "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT,
                }
            ),
        )

    @application.exception_handler(StorageError)
    async def storage_exception_handler(_request: Request, exc: StorageError):
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "Storage Error",
                "detail": str(exc),
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
            },
        )

    @application.get("/", tags=["Health"])
    def root():
        return {
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "status": "running",
            "docs_url": "/docs",
        }

    @application.get("/health", tags=["Health"])
    def health_check():
        store = get_storage_service()
        complaints = store.get_all_records("complaints.json")
        return {
            "status": "healthy",
            "ai_mode": settings.active_ai_provider(),
            "embedding_model": settings.EMBEDDING_MODEL,
            "storage_ready": True,
            "stored_complaints": len(complaints),
        }

    application.include_router(auth_routes.router)
    application.include_router(ai_routes.router)
    application.include_router(complaint_routes.router)
    application.include_router(complaint_intelligence_routes.router)
    application.include_router(tracking_routes.router)
    application.include_router(dna_routes.router)
    application.include_router(rootcause_routes.router)
    application.include_router(recovery_routes.router)
    application.include_router(dashboard_routes.router)

    return application


app = create_app()
