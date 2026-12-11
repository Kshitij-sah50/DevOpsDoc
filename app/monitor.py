"""Multi-service health monitor, HTTP probing, analytics, and report generation."""

import asyncio
import csv
import io
import json
import platform
import socket
import time

import fastapi
import httpx

from app.config import Settings
from app.database import DatabaseStore, utc_now_iso
from app.schemas import (
    BackendState,
    ComponentCheck,
    DashboardStatusResponse,
    DeploymentInfo,
    HealthResponse,
    HealthState,
    HistoryResponse,
    MetricsSummary,
    MonitoredService,
    ProbeResponse,
)
from app.telemetry import TelemetryCollector


def format_uptime(seconds: float) -> str:
    """Format elapsed seconds into a compact human-readable duration."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)

    if days > 0:
        return f"{days}d {hours:02d}h {minutes:02d}m {secs:02d}s"
    if hours > 0:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s"


class HealthMonitor:
    """Coordinates component checks, multi-service HTTP probes, and analytics."""

    _REQUIRED_ASSETS = ("index.html", "styles.css", "app.js")

    def __init__(self, settings: Settings, store: DatabaseStore) -> None:
        self._settings = settings
        self._store = store
        self._telemetry = TelemetryCollector(settings.db_path)
        self._started_at_iso = utc_now_iso()
        self._monotonic_start = time.monotonic()

    def uptime_seconds(self) -> float:
        """Return application uptime in seconds."""
        return round(max(0.0, time.monotonic() - self._monotonic_start), 2)

    def _run_component_checks(self) -> list[ComponentCheck]:
        """Inspect API, database, static assets, and runtime readiness."""
        missing_assets = [
            name
            for name in self._REQUIRED_ASSETS
            if not (self._settings.static_dir / name).is_file()
        ]
        if missing_assets:
            assets_check = ComponentCheck(
                name="dashboard_assets",
                status="degraded",
                details=f"Missing static assets: {', '.join(missing_assets)}",
            )
        else:
            assets_check = ComponentCheck(
                name="dashboard_assets",
                status="healthy",
                details="Dashboard HTML, CSS, and JS assets are present.",
            )

        try:
            _ = self._store.get_monitor_settings()
            db_check = ComponentCheck(
                name="sqlite_storage",
                status="healthy",
                details=f"SQLite persistence active ({self._settings.db_path.name}).",
            )
        except Exception as exc:
            db_check = ComponentCheck(
                name="sqlite_storage",
                status="degraded",
                details=f"SQLite storage check failed: {exc}",
            )

        runtime_mode = "Docker Container" if self._settings.containerized else "Local Process"
        return [
            ComponentCheck(
                name="api_server",
                status="healthy",
                details="FastAPI service is active and accepting HTTP requests.",
            ),
            ComponentCheck(
                name="health_endpoint",
                status="healthy",
                details="Health probe endpoint is responding normally.",
            ),
            db_check,
            assets_check,
            ComponentCheck(
                name="runtime_environment",
                status="healthy",
                details=f"Running in {runtime_mode} ({self._settings.app_env}).",
            ),
        ]

    @staticmethod
    def _aggregate_status(checks: list[ComponentCheck]) -> tuple[HealthState, BackendState]:
        """Derive overall health and backend states from component checks."""
        if any(item.status != "healthy" for item in checks):
            return "degraded", "degraded"
        return "healthy", "running"

    def get_probe(self) -> ProbeResponse:
        """Return a fast probe response suitable for Docker HEALTHCHECK."""
        checks = self._run_component_checks()
        overall_status, _ = self._aggregate_status(checks)
        return ProbeResponse(
            status=overall_status,
            service=self._settings.app_name,
            version=self._settings.app_version,
            timestamp=utc_now_iso(),
        )

    def get_health(self, *, source: str = "api", record: bool = True) -> HealthResponse:
        """Run core component health diagnostics and optionally record in SQLite."""
        started = time.perf_counter()
        checks = self._run_component_checks()
        overall_status, backend_status = self._aggregate_status(checks)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        uptime = self.uptime_seconds()
        timestamp = utc_now_iso()

        if record:
            builtin_id = self._store.get_builtin_service_id()
            if builtin_id is not None:
                self._store.update_service_probe_result(
                    service_id=builtin_id,
                    status=overall_status,
                    latency_ms=duration_ms,
                    http_code=200,
                    checked_at=timestamp,
                    error=None if overall_status == "healthy" else "Component degraded",
                )
            self._store.record_health_check(
                service_id=builtin_id,
                service_name=f"{self._settings.app_name} Core",
                timestamp=timestamp,
                status=overall_status,
                source=source,
                response_time_ms=duration_ms,
                http_status=200,
                details="Core component diagnostics",
            )

        return HealthResponse(
            status=overall_status,
            app_name=self._settings.app_name,
            version=self._settings.app_version,
            tagline=self._settings.app_tagline,
            backend_status=backend_status,
            timestamp=timestamp,
            started_at=self._started_at_iso,
            uptime_seconds=uptime,
            uptime_human=format_uptime(uptime),
            check_duration_ms=duration_ms,
            checks=checks,
        )

    async def probe_service(
        self,
        service: MonitoredService,
        *,
        source: str = "ping",
        record: bool = True,
    ) -> MonitoredService:
        """Execute a health check against a built-in or HTTP target service."""
        runtime_cfg = self._store.get_monitor_settings()
        warn_threshold_ms = max(service.latency_warn_ms, runtime_cfg.latency_warn_ms)
        checked_at = utc_now_iso()

        if service.url == "self://internal":
            started = time.perf_counter()
            checks = self._run_component_checks()
            status, _ = self._aggregate_status(checks)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            http_code: int | None = 200
            error = None if status == "healthy" else "Core component check reported degraded"
        else:
            started = time.perf_counter()
            http_code = None
            error = None
            status: HealthState = "healthy"
            try:
                async with httpx.AsyncClient(
                    timeout=runtime_cfg.probe_timeout_sec,
                    trust_env=False,
                    follow_redirects=False,
                ) as client:
                    response = await client.get(service.url)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                http_code = response.status_code

                if response.status_code != service.expected_status:
                    status = "offline" if response.status_code >= 500 else "degraded"
                    error = (
                        f"HTTP {response.status_code} (expected {service.expected_status})"
                    )
                elif latency_ms > warn_threshold_ms:
                    status = "degraded"
                    error = (
                        f"Latency {latency_ms:.1f} ms exceeded {warn_threshold_ms:.0f} ms threshold"
                    )
            except httpx.TimeoutException:
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                status = "offline"
                error = f"Timed out after {runtime_cfg.probe_timeout_sec:.1f}s"
            except httpx.RequestError as exc:
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                status = "offline"
                error = str(exc)[:180] or "Connection failed"

        updated = self._store.update_service_probe_result(
            service_id=service.id,
            status=status,
            latency_ms=latency_ms,
            http_code=http_code,
            checked_at=checked_at,
            error=error,
        )
        if record:
            self._store.record_health_check(
                service_id=service.id,
                service_name=service.name,
                timestamp=checked_at,
                status=status,
                source=source,
                response_time_ms=latency_ms,
                http_status=http_code,
                details=error or "OK",
            )
        return updated if updated is not None else service

    async def probe_all_services(self, *, source: str = "dashboard") -> list[MonitoredService]:
        """Probe every registered service concurrently."""
        services = self._store.list_services()
        if not services:
            return []
        tasks = [self.probe_service(svc, source=source, record=True) for svc in services]
        return list(await asyncio.gather(*tasks))

    def get_deployment_info(self) -> DeploymentInfo:
        """Collect runtime host and deployment metadata."""
        return DeploymentInfo(
            environment=self._settings.app_env,
            containerized=self._settings.containerized,
            runtime_mode="Docker Container" if self._settings.containerized else "Local Python",
            hostname=socket.gethostname(),
            os=f"{platform.system()} {platform.release()}",
            python_version=platform.python_version(),
            fastapi_version=fastapi.__version__,
            port=self._settings.app_port,
            started_at=self._started_at_iso,
            db_path=str(self._settings.db_path),
        )

    def get_history(self) -> HistoryResponse:
        """Return bounded recent health-check history from SQLite."""
        total, recent = self._store.get_recent_checks(self._settings.history_limit)
        return HistoryResponse(
            total_health_checks=total,
            history_count=len(recent),
            history_limit=self._settings.history_limit,
            recent_checks=recent,
        )

    async def get_dashboard_status(
        self,
        *,
        source: str = "dashboard",
        record: bool = True,
    ) -> DashboardStatusResponse:
        """Build the aggregated dashboard telemetry, services, analytics, and logs payload."""
        if record:
            services = await self.probe_all_services(source=source)
        else:
            services = self._store.list_services()

        health = self.get_health(source=source, record=False)

        # Surface degraded overall state if a monitored service is offline/degraded while core is up.
        if health.status == "healthy":
            if any(svc.last_status == "offline" for svc in services):
                health.status = "degraded"
            elif any(svc.last_status == "degraded" for svc in services):
                health.status = "degraded"

        history = self.get_history()
        analytics = self._store.get_analytics(series_limit=20)
        deployments = self._store.list_deployments(limit=25)
        logs = self._store.list_logs(level="ALL", limit=40)
        telemetry = self._telemetry.collect()
        cfg = self._store.get_monitor_settings()

        return DashboardStatusResponse(
            health=health,
            deployment=self.get_deployment_info(),
            telemetry=telemetry,
            services=services,
            analytics=analytics,
            metrics=MetricsSummary(
                total_health_checks=history.total_health_checks,
                history_count=history.history_count,
                history_limit=history.history_limit,
                recent_checks=history.recent_checks,
            ),
            recent_deployments=deployments,
            recent_logs=logs,
            settings=cfg,
        )

    def export_report_json(self) -> str:
        """Serialize a full snapshot of health, services, deployments, and logs to JSON."""
        total, recent = self._store.get_recent_checks(50)
        payload = {
            "generated_at": utc_now_iso(),
            "app_name": self._settings.app_name,
            "app_version": self._settings.app_version,
            "deployment": self.get_deployment_info().model_dump(),
            "telemetry": self._telemetry.collect().model_dump(),
            "analytics": self._store.get_analytics(series_limit=50).model_dump(),
            "services": [s.model_dump() for s in self._store.list_services()],
            "deployments": [d.model_dump() for d in self._store.list_deployments(limit=50)],
            "total_checks": total,
            "recent_checks": [c.model_dump() for c in recent],
            "activity_logs": [l.model_dump() for l in self._store.list_logs(limit=100)],
        }
        return json.dumps(payload, indent=2)

    def export_report_csv(self) -> str:
        """Serialize recent health-check history into CSV format."""
        _, recent = self._store.get_recent_checks(100)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "id",
                "timestamp",
                "service_name",
                "status",
                "source",
                "response_time_ms",
                "http_status",
                "details",
            ]
        )
        for item in recent:
            writer.writerow(
                [
                    item.id,
                    item.timestamp,
                    item.service_name,
                    item.status,
                    item.source,
                    item.response_time_ms,
                    item.http_status if item.http_status is not None else "",
                    item.details or "",
                ]
            )
        return buffer.getvalue()
