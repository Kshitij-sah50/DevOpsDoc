"""FastAPI entrypoint and HTTP route definitions for DevOpsDock."""

from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.database import DatabaseStore
from app.monitor import HealthMonitor
from app.schemas import (
    ActivityLogEntry,
    DashboardStatusResponse,
    DeploymentCreate,
    DeploymentRecord,
    HealthResponse,
    HistoryResponse,
    MonitoredService,
    MonitorSettingsPayload,
    ProbeResponse,
    ServiceCreate,
)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the DevOpsDock FastAPI application."""
    app_settings = custom_settings if custom_settings is not None else Settings.from_env()
    store = DatabaseStore(app_settings)
    monitor = HealthMonitor(app_settings, store)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            store.close()

    application = FastAPI(
        title=app_settings.app_name,
        description=app_settings.app_tagline,
        version=app_settings.app_version,
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.store = store
    application.state.monitor = monitor

    if app_settings.static_dir.is_dir():
        application.mount(
            "/static",
            StaticFiles(directory=str(app_settings.static_dir)),
            name="static",
        )

    @application.get("/", include_in_schema=False)
    def serve_dashboard() -> FileResponse:
        """Serve the centralized DevOpsDock web dashboard."""
        index_path = app_settings.static_dir / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Dashboard UI file not found.")
        return FileResponse(str(index_path))

    @application.get("/health", response_model=ProbeResponse, tags=["Health"])
    def health_probe() -> ProbeResponse:
        """Lightweight liveness probe used by Docker HEALTHCHECK and scripts."""
        return monitor.get_probe()

    @application.get("/api/health", response_model=HealthResponse, tags=["Health"])
    def api_health(
        source: str = Query(default="api", max_length=32),
        record: bool = Query(default=True),
    ) -> HealthResponse:
        """Return detailed application and backend component health status."""
        return monitor.get_health(source=source, record=record)

    @application.get("/api/status", response_model=DashboardStatusResponse, tags=["Dashboard"])
    async def api_status(
        source: str = Query(default="dashboard", max_length=32),
        record: bool = Query(default=True),
    ) -> DashboardStatusResponse:
        """Return combined health, telemetry, services, analytics, deployments, and logs."""
        return await monitor.get_dashboard_status(source=source, record=record)

    @application.get("/api/history", response_model=HistoryResponse, tags=["History"])
    def api_history() -> HistoryResponse:
        """Return recent SQLite-persisted health check history."""
        return monitor.get_history()

    @application.delete("/api/history", response_model=HistoryResponse, tags=["History"])
    def clear_api_history() -> HistoryResponse:
        """Clear stored historical health check records."""
        store.clear_health_history()
        return monitor.get_history()

    # --- Multi-App Service Monitoring Endpoints ---

    @application.get("/api/services", response_model=list[MonitoredService], tags=["Services"])
    def list_services() -> list[MonitoredService]:
        """List all monitored services."""
        return store.list_services()

    @application.post(
        "/api/services",
        response_model=MonitoredService,
        status_code=201,
        tags=["Services"],
    )
    async def register_service(payload: ServiceCreate) -> MonitoredService:
        """Register a new target HTTP service and immediately run its first health probe."""
        created = store.create_service(payload)
        return await monitor.probe_service(created, source="initial-probe", record=True)

    @application.post(
        "/api/services/check-all",
        response_model=list[MonitoredService],
        tags=["Services"],
    )
    async def check_all_services() -> list[MonitoredService]:
        """Concurrently probe all monitored services."""
        return await monitor.probe_all_services(source="check-all")

    @application.post(
        "/api/services/{service_id}/check",
        response_model=MonitoredService,
        tags=["Services"],
    )
    async def check_single_service(service_id: int) -> MonitoredService:
        """Probe one registered service immediately."""
        service = store.get_service(service_id)
        if service is None:
            raise HTTPException(status_code=404, detail="Service not found.")
        return await monitor.probe_service(service, source="manual-ping", record=True)

    @application.delete("/api/services/{service_id}", tags=["Services"])
    def delete_service(service_id: int) -> dict[str, str]:
        """Remove a custom registered service."""
        deleted, message = store.delete_service(service_id)
        if not deleted:
            status_code = 400 if "cannot be removed" in message else 404
            raise HTTPException(status_code=status_code, detail=message)
        return {"detail": message}

    # --- Deployment History Endpoints ---

    @application.get("/api/deployments", response_model=list[DeploymentRecord], tags=["Deployments"])
    def list_deployments() -> list[DeploymentRecord]:
        """List deployment and release history."""
        return store.list_deployments()

    @application.post(
        "/api/deployments",
        response_model=DeploymentRecord,
        status_code=201,
        tags=["Deployments"],
    )
    def log_deployment(payload: DeploymentCreate) -> DeploymentRecord:
        """Record a new deployment entry."""
        return store.create_deployment(payload)

    @application.post(
        "/api/deployments/{deployment_id}/rollback",
        response_model=DeploymentRecord,
        status_code=201,
        tags=["Deployments"],
    )
    def rollback_deployment(deployment_id: int) -> DeploymentRecord:
        """Record a rollback event referencing an earlier deployment."""
        rolled_back = store.rollback_deployment(deployment_id)
        if rolled_back is None:
            raise HTTPException(status_code=404, detail="Deployment record not found.")
        return rolled_back

    # --- Logs, Threshold Settings, & Report Export ---

    @application.get("/api/logs", response_model=list[ActivityLogEntry], tags=["Logs"])
    def list_logs(
        level: Literal["ALL", "INFO", "WARN", "ERROR"] = Query(default="ALL"),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[ActivityLogEntry]:
        """Retrieve filtered incident alerts and platform activity logs."""
        return store.list_logs(level=level, limit=limit)

    @application.get("/api/settings", response_model=MonitorSettingsPayload, tags=["Settings"])
    def get_settings() -> MonitorSettingsPayload:
        """Return configurable monitoring thresholds."""
        return store.get_monitor_settings()

    @application.put("/api/settings", response_model=MonitorSettingsPayload, tags=["Settings"])
    def update_settings(payload: MonitorSettingsPayload) -> MonitorSettingsPayload:
        """Update configurable latency warning and timeout thresholds."""
        return store.update_monitor_settings(payload)

    @application.get("/api/report", tags=["Reports"])
    def download_report(
        format: Literal["json", "csv"] = Query(default="json"),
    ) -> Response:
        """Export a downloadable JSON or CSV monitoring report."""
        if format == "csv":
            content = monitor.export_report_csv()
            return Response(
                content=content,
                media_type="text/csv",
                headers={
                    "Content-Disposition": 'attachment; filename="devopsdock-health-report.csv"'
                },
            )
        content = monitor.export_report_json()
        return Response(
            content=content,
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="devopsdock-report.json"'
            },
        )

    return application


app = create_app()
