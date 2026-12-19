"""FastAPI application factory and uvicorn entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.blueprint import router as blueprint_router
from app.api.debug import router as debug_router
from app.api.disputes import router as disputes_router
from app.api.events import router as events_router
from app.api.guest_clusters import router as guest_clusters_router
from app.api.guests import router as guests_router
from app.api.health import router as health_router
from app.api.organiser_clusters import router as organiser_clusters_router
from app.api.plans import router as plans_router
from app.api.public import router as public_router
from app.api.queue import router as queue_router
from app.api.readiness import router as readiness_router
from app.api.setup import router as setup_router
from app.auth.jwt import CognitoJwtVerifier
from app.config import Settings, get_settings
from app.domain.services.seed_redesign import seed_redesign_demo_event
from app.domain.services.seed_sample4 import seed_sample_event_4
from app.errors import register_exception_handlers
from app.logging import RequestLoggingMiddleware, configure_logging
from app.middleware import RequestSizeLimitMiddleware
from app.plans import OrToolsCpSatPlanGenerator
from app.repo.dynamodb import DynamoDBEventRepository
from app.repo.memory import InMemoryEventRepository
from app.storage.guest_csv import S3GuestCsvStorage
from app.storage.memory import InMemoryBlueprintStorage
from app.storage.s3 import S3BlueprintStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings if settings is not None else get_settings()

    application = FastAPI(
        title="Shaadi Seating Solver API",
        version="0.1.0",
    )
    application.state.settings = resolved_settings
    application.state.event_repo = (
        DynamoDBEventRepository(resolved_settings.table_name)
        if resolved_settings.table_name
        else InMemoryEventRepository()
    )
    application.state.blueprint_storage = (
        S3BlueprintStorage(resolved_settings.blueprints_bucket)
        if resolved_settings.blueprints_bucket
        else InMemoryBlueprintStorage()
    )
    application.state.guest_csv_storage = (
        S3GuestCsvStorage(resolved_settings.blueprints_bucket)
        if resolved_settings.blueprints_bucket
        else None
    )
    application.state.plan_generator = OrToolsCpSatPlanGenerator()
    if (
        resolved_settings.env == "local"
        and resolved_settings.auth_mode == "dev"
        and not resolved_settings.table_name
    ):
        seed_redesign_demo_event(application.state.event_repo)
        seed_sample_event_4(
            application.state.event_repo,
            application.state.plan_generator,
            resolved_settings,
        )
    application.state.jwt_verifier = (
        CognitoJwtVerifier(
            issuer=resolved_settings.cognito_issuer,
            client_id=resolved_settings.cognito_client_id,
        )
        if resolved_settings.auth_mode == "cognito"
        else None
    )

    if resolved_settings.debug_routes:
        application.include_router(debug_router, prefix="/api/v1")

    register_exception_handlers(application)
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(events_router, prefix="/api/v1")
    application.include_router(setup_router, prefix="/api/v1")
    application.include_router(guests_router, prefix="/api/v1")
    application.include_router(disputes_router, prefix="/api/v1")
    application.include_router(blueprint_router, prefix="/api/v1")
    application.include_router(readiness_router, prefix="/api/v1")
    application.include_router(plans_router, prefix="/api/v1")
    application.include_router(queue_router, prefix="/api/v1")
    application.include_router(organiser_clusters_router, prefix="/api/v1")
    application.include_router(public_router, prefix="/api/v1")
    application.include_router(guest_clusters_router, prefix="/api/v1")
    if resolved_settings.debug_routes:
        application.include_router(debug_router, prefix="/api/v1")

    # Starlette executes add_middleware in LIFO order:
    # RequestLoggingMiddleware -> CORSMiddleware (local) -> RequestSizeLimitMiddleware.
    application.add_middleware(
        RequestSizeLimitMiddleware,
        max_bytes=resolved_settings.max_request_body_bytes,
    )
    if resolved_settings.env == "local":
        application.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    application.add_middleware(
        RequestLoggingMiddleware,
        logger=configure_logging(),
    )

    return application


app = create_app()
