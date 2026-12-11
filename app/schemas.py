"""Pydantic request and response schemas for DevOpsDock APIs."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


HealthState = Literal["healthy", "degraded", "offline", "unknown"]
BackendState = Literal["running", "degraded", "offline"]
DeploymentStatus = Literal["deployed", "rolled_back", "failed", "in_progress"]
LogLevel = Literal["INFO", "WARN", "ERROR"]


class ComponentCheck(BaseModel):
    """Health result for an individual application component."""

    name: str
    status: Literal["healthy", "degraded"]
    details: str


class ProbeResponse(BaseModel):
    """Lightweight response returned by the container /health probe endpoint."""

    status: HealthState
    service: str
    version: str
    timestamp: str


class HealthResponse(BaseModel):
    """Detailed health-check payload returned by /api/health."""

    status: HealthState
    app_name: str
    version: str
    tagline: str
    backend_status: BackendState
    timestamp: str
    started_at: str
    uptime_seconds: float
    uptime_human: str
    check_duration_ms: float
    checks: list[ComponentCheck]


class DeploymentInfo(BaseModel):
    """Runtime and container deployment metadata for the dashboard."""

    environment: str
    containerized: bool
    runtime_mode: str
    hostname: str
    os: str
    python_version: str
    fastapi_version: str
    port: int
    started_at: str
    db_path: str


class SystemTelemetry(BaseModel):
    """Lightweight host/container CPU, memory, and disk usage metrics."""

    cpu_cores: int
    cpu_usage_percent: float | None = None
    load_average_1m: float | None = None
    memory_total_mb: float | None = None
    memory_used_mb: float | None = None
    memory_usage_percent: float | None = None
    process_rss_mb: float | None = None
    disk_total_gb: float
    disk_used_gb: float
    disk_free_gb: float
    disk_usage_percent: float


class ServiceCreate(BaseModel):
    """Payload to register a new HTTP service for monitoring."""

    name: str = Field(..., min_length=2, max_length=64)
    url: str = Field(..., min_length=8, max_length=300)
    environment: str = Field(default="docker", min_length=2, max_length=32)
    expected_status: int = Field(default=200, ge=100, le=599)
    latency_warn_ms: float = Field(default=250.0, ge=10.0, le=10000.0)

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError("URL must start with http:// or https://")
        return cleaned


class MonitoredService(BaseModel):
    """Registered target service and its latest probe status."""

    id: int
    name: str
    url: str
    environment: str
    expected_status: int
    latency_warn_ms: float
    is_builtin: bool
    last_status: HealthState
    last_latency_ms: float | None = None
    last_http_code: int | None = None
    last_checked_at: str | None = None
    last_error: str | None = None
    created_at: str


class HealthHistoryEntry(BaseModel):
    """Single recorded health-check event."""

    id: int
    service_id: int | None = None
    service_name: str
    timestamp: str
    status: HealthState
    source: str
    response_time_ms: float
    http_status: int | None = None
    details: str | None = None


class AnalyticsSummary(BaseModel):
    """Aggregated uptime, latency, and status distribution analytics."""

    total_checks: int
    uptime_percentage: float
    avg_latency_ms: float
    min_latency_ms: float
    max_latency_ms: float
    healthy_count: int
    degraded_count: int
    offline_count: int
    latency_series: list[HealthHistoryEntry]


class MetricsSummary(BaseModel):
    """Summary counters and bounded recent health-check log."""

    total_health_checks: int
    history_count: int
    history_limit: int
    recent_checks: list[HealthHistoryEntry]


class DeploymentCreate(BaseModel):
    """Payload for logging a new deployment or release."""

    service_name: str = Field(..., min_length=2, max_length=64)
    version: str = Field(..., min_length=1, max_length=32)
    environment: str = Field(default="docker", min_length=2, max_length=32)
    image_tag: str = Field(..., min_length=2, max_length=128)
    commit_sha: str = Field(default="", max_length=40)
    status: DeploymentStatus = "deployed"
    deployed_by: str = Field(default="kshitij", min_length=1, max_length=64)
    notes: str = Field(default="", max_length=280)


class DeploymentRecord(BaseModel):
    """Persisted deployment log entry."""

    id: int
    service_name: str
    version: str
    environment: str
    image_tag: str
    commit_sha: str
    status: DeploymentStatus
    deployed_by: str
    notes: str
    deployed_at: str


class ActivityLogEntry(BaseModel):
    """Incident alert or platform activity entry."""

    id: int
    timestamp: str
    level: LogLevel
    category: str
    service_name: str
    message: str


class MonitorSettingsPayload(BaseModel):
    """Configurable alert thresholds stored in SQLite."""

    latency_warn_ms: float = Field(..., ge=20.0, le=10000.0)
    probe_timeout_sec: float = Field(..., ge=0.5, le=15.0)


class DashboardStatusResponse(BaseModel):
    """Aggregated payload consumed by the DevOpsDock dashboard."""

    health: HealthResponse
    deployment: DeploymentInfo
    telemetry: SystemTelemetry
    services: list[MonitoredService]
    analytics: AnalyticsSummary
    metrics: MetricsSummary
    recent_deployments: list[DeploymentRecord]
    recent_logs: list[ActivityLogEntry]
    settings: MonitorSettingsPayload


class HistoryResponse(BaseModel):
    """Payload returned by /api/history endpoints."""

    total_health_checks: int
    history_count: int
    history_limit: int
    recent_checks: list[HealthHistoryEntry]
