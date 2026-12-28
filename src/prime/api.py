"""FastAPI application factory and versioned PRIME API."""

from __future__ import annotations

import base64
import binascii
import hmac
import logging
import os
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .analytics import AssetEnvelope, assess_condition
from .database import Store
from .monitoring import build_operational_metrics
from .reports import build_fleet_report
from .schemas import AssetCreate, HealthResponse, TelemetryCreate, TelemetryResponse

logger = logging.getLogger("prime")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# In a wheel install the package lives in site-packages, not beside the web assets.
# Docker and deployments can point PRIME_WEB_ROOT at the copied static directory.
WEB_ROOT = Path(os.getenv("PRIME_WEB_ROOT", str(PROJECT_ROOT / "web"))).resolve()


def create_app(store: Store | None = None, *, seed_demo: bool | None = None) -> FastAPI:
    """Create an application instance. Tests can inject an isolated SQLite store."""
    database_path = os.getenv("PRIME_DATABASE_PATH", "data/prime.db")
    active_store = store or Store(database_path)
    auth_username = os.getenv("PRIME_AUTH_USERNAME", "")
    auth_password = os.getenv("PRIME_AUTH_PASSWORD", "")
    if bool(auth_username) != bool(auth_password):
        raise RuntimeError("Set both PRIME_AUTH_USERNAME and PRIME_AUTH_PASSWORD, or leave both empty")
    try:
        stale_after_minutes = int(os.getenv("PRIME_STALE_AFTER_MINUTES", "60"))
    except ValueError as exc:
        raise RuntimeError("PRIME_STALE_AFTER_MINUTES must be an integer") from exc
    if not 1 <= stale_after_minutes <= 43200:
        raise RuntimeError("PRIME_STALE_AFTER_MINUTES must be between 1 and 43200")

    demo_setting = os.getenv("PRIME_DEMO_MODE", "true").strip().lower()
    demo_enabled = (
        demo_setting in {"1", "true", "yes", "on"}
        if seed_demo is None
        else seed_demo
    )
    if demo_enabled:
        active_store.seed_demo()

    application = FastAPI(
        title="PRIME | Power Reliability Intelligence",
        summary="Operational visibility, condition scoring, and early-warning alerts for power assets.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    application.state.store = active_store
    application.add_middleware(GZipMiddleware, minimum_size=800)

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        request_id = uuid4().hex
        request.state.request_id = request_id
        started_at = perf_counter()
        if auth_username and auth_password and request.url.path != "/api/v1/health":
            authorization = request.headers.get("authorization", "")
            authenticated = False
            if authorization.startswith("Basic "):
                try:
                    decoded = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
                    username, separator, password = decoded.partition(":")
                    authenticated = bool(separator) and all(
                        (
                            hmac.compare_digest(
                                username.encode("utf-8"), auth_username.encode("utf-8")
                            ),
                            hmac.compare_digest(
                                password.encode("utf-8"), auth_password.encode("utf-8")
                            ),
                        )
                    )
                except (ValueError, UnicodeDecodeError, binascii.Error):
                    authenticated = False
            if not authenticated:
                denied = JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required"},
                    headers={"WWW-Authenticate": 'Basic realm="PRIME Operations", charset="UTF-8"'},
                )
                denied.headers["X-Content-Type-Options"] = "nosniff"
                denied.headers["X-Frame-Options"] = "DENY"
                denied.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                denied.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                denied.headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; "
                    "base-uri 'self'; frame-ancestors 'none'"
                )
                denied.headers["X-Request-ID"] = request_id
                logger.info(
                    "request_complete request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
                    request_id, request.method, request.url.path, denied.status_code,
                    (perf_counter() - started_at) * 1000,
                )
                return denied
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_complete request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
            request_id, request.method, request.url.path, response.status_code,
            (perf_counter() - started_at) * 1000,
        )
        return response

    if WEB_ROOT.exists():
        application.mount("/static", StaticFiles(directory=WEB_ROOT), name="static")

    @application.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        index_file = WEB_ROOT / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=503, detail="Dashboard assets are not installed")
        return FileResponse(index_file)

    @application.get("/api/v1/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="PRIME API", version=__version__)

    @application.get("/api/v1/ready", tags=["system"])
    def readiness() -> dict[str, Any]:
        try:
            active_store.check_database()
        except Exception as exc:
            logger.exception("PRIME database readiness check failed")
            raise HTTPException(status_code=503, detail="Database is not ready") from exc
        return {"status": "ready", "checks": {"database": "ok"}}

    @application.get("/api/v1/metrics", tags=["operations"])
    def operational_metrics() -> dict[str, Any]:
        return build_operational_metrics(active_store, stale_after_minutes=stale_after_minutes)

    @application.get("/api/v1/reports/fleet", tags=["reports"])
    def fleet_report(hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
        return build_fleet_report(active_store, hours=hours)

    @application.get("/api/v1/audit/events", tags=["audit"])
    def audit_events(
        entity_type: str | None = Query(default=None, pattern="^(asset|telemetry)$"),
        entity_id: str | None = Query(default=None, min_length=1, max_length=64),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        items = active_store.list_audit_events(
            limit=limit, entity_type=entity_type, entity_id=entity_id
        )
        return {"items": items, "total": len(items)}

    @application.get("/api/v1/overview", tags=["operations"])
    def overview() -> dict[str, Any]:
        assets = active_store.list_assets()
        alerts = active_store.list_alerts(active_only=True, limit=1000)
        risks = [asset["risk_index"] for asset in assets if asset["risk_index"] is not None]
        risk_assets = [asset for asset in assets if asset["risk_level"] in ("HIGH", "CRITICAL")]
        total_capacity = sum(asset["rated_capacity_mw"] for asset in assets)
        return {
            "asset_count": len(assets),
            "at_risk_count": len(risk_assets),
            "active_alert_count": len(alerts),
            "average_risk_index": round(sum(risks) / len(risks)) if risks else 0,
            "total_capacity_mw": round(total_capacity, 1),
            "telemetry_count": active_store.telemetry_count(),
            "last_updated": max((asset["last_seen"] or "" for asset in assets), default=None),
            "top_risk_assets": assets[:5],
        }

    @application.get("/api/v1/assets", tags=["assets"])
    def list_assets(status: str | None = Query(default=None, pattern="^(NORMAL|WATCH|HIGH|CRITICAL)$")) -> dict[str, Any]:
        assets = active_store.list_assets()
        if status:
            assets = [asset for asset in assets if asset["risk_level"] == status]
        return {"items": assets, "total": len(assets)}

    @application.post("/api/v1/assets", status_code=201, tags=["assets"])
    def create_asset(payload: AssetCreate, request: Request) -> dict[str, Any]:
        try:
            asset = active_store.create_asset(
                payload.model_dump(),
                actor=auth_username or "anonymous",
                request_id=request.state.request_id,
            )
        except Exception as exc:
            # SQLite uniqueness violations are converted to a client-facing conflict.
            if "UNIQUE constraint failed" in str(exc):
                raise HTTPException(status_code=409, detail="An asset with this asset_id already exists") from exc
            logger.exception("Unable to create asset")
            raise HTTPException(status_code=500, detail="Unable to create asset") from exc
        return asset

    @application.get("/api/v1/assets/{asset_id}", tags=["assets"])
    def get_asset(asset_id: str) -> dict[str, Any]:
        asset = active_store.get_asset(asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail="Asset not found")
        return asset

    @application.get("/api/v1/assets/{asset_id}/history", tags=["telemetry"])
    def asset_history(
        asset_id: str,
        hours: int = Query(default=168, ge=1, le=720),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict[str, Any]:
        if active_store.get_asset(asset_id) is None:
            raise HTTPException(status_code=404, detail="Asset not found")
        items = active_store.history(asset_id=asset_id, hours=hours, limit=limit)
        return {"items": items, "total": len(items), "hours": hours}

    @application.get("/api/v1/telemetry", tags=["telemetry"])
    def telemetry_history(
        hours: int = Query(default=24, ge=1, le=720),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict[str, Any]:
        items = active_store.history(hours=hours, limit=limit)
        return {"items": items, "total": len(items), "hours": hours}

    @application.post("/api/v1/telemetry", response_model=TelemetryResponse, status_code=202, tags=["telemetry"])
    def ingest_telemetry(
        payload: TelemetryCreate,
        request: Request,
        idempotency_key: str | None = Header(
            default=None,
            alias="Idempotency-Key",
            min_length=8,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ) -> TelemetryResponse:
        asset = active_store.get_asset(payload.asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail="Asset not found; register the asset before sending telemetry")
        assessment = assess_condition(
            temperature_c=payload.temperature_c,
            vibration_mm_s=payload.vibration_mm_s,
            voltage_kv=payload.voltage_kv,
            load_mw=payload.load_mw,
            envelope=AssetEnvelope(asset["rated_capacity_mw"], asset["rated_voltage_kv"]),
        )
        try:
            telemetry_id = active_store.add_telemetry(
                payload.asset_id,
                payload.model_dump(),
                assessment,
                actor=auth_username or "anonymous",
                request_id=request.state.request_id,
                idempotency_key=idempotency_key,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return TelemetryResponse(
            accepted=True,
            telemetry_id=telemetry_id,
            asset_id=payload.asset_id,
            risk_index=assessment.risk_index,
            risk_level=assessment.risk_level,
            components=assessment.components,
            factors=assessment.factors,
            recommendation=assessment.recommendation,
        )

    @application.get("/api/v1/alerts", tags=["alerts"])
    def alerts(
        active_only: bool = True,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        items = active_store.list_alerts(active_only=active_only, limit=limit)
        return {"items": items, "total": len(items)}

    return application


app = create_app()
