"""Core API, dashboard asset serving, history, and degradation tests for DevOpsDock."""

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.monitor import format_uptime


def build_test_client(
    tmp_path: Path,
    *,
    static_dir: Path | None = None,
    history_limit: int = 10,
    sample_url: str | None = None,
) -> tuple[TestClient, Path]:
    """Create an isolated TestClient backed by a temporary SQLite database."""
    default_settings = Settings.from_env(
        static_dir=static_dir,
        db_path=tmp_path / "devopsdock_test.db",
    )
    test_settings = Settings(
        app_name=default_settings.app_name,
        app_version=default_settings.app_version,
        app_tagline=default_settings.app_tagline,
        app_env="test",
        app_port=8000,
        containerized=False,
        history_limit=history_limit,
        latency_warn_ms=250.0,
        probe_timeout_sec=2.0,
        sample_service_url=sample_url,
        static_dir=default_settings.static_dir,
        db_path=default_settings.db_path,
    )
    return TestClient(create_app(test_settings)), test_settings.db_path


def test_dashboard_and_static_assets_served(tmp_path: Path) -> None:
    """Dashboard HTML, CSS, and JS should be served with HTTP 200."""
    client, _ = build_test_client(tmp_path)
    with client:
        home = client.get("/")
        assert home.status_code == 200
        assert "DevOpsDock" in home.text
        assert 'id="refresh-btn"' in home.text
        assert 'id="latency-chart-svg"' in home.text

        css = client.get("/static/styles.css")
        assert css.status_code == 200
        assert "--healthy" in css.text

        js = client.get("/static/app.js")
        assert js.status_code == 200
        assert "/api/status" in js.text


def test_lightweight_health_probe(tmp_path: Path) -> None:
    """GET /health should return liveness status, metadata, and ISO timestamp."""
    client, _ = build_test_client(tmp_path)
    with client:
        response = client.get("/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "healthy"
        assert payload["service"] == "DevOpsDock"
        assert payload["version"] == "2.0.0"
        datetime.fromisoformat(payload["timestamp"])


def test_detailed_api_health_and_record_flag(tmp_path: Path) -> None:
    """GET /api/health returns component checks and respects record=false."""
    client, _ = build_test_client(tmp_path)
    with client:
        no_record = client.get("/api/health?record=false")
        assert no_record.status_code == 200
        assert client.get("/api/history").json()["total_health_checks"] == 0

        recorded = client.get("/api/health?source=pytest-check")
        assert recorded.status_code == 200
        body = recorded.json()
        assert body["status"] == "healthy"
        assert body["backend_status"] == "running"
        assert body["uptime_seconds"] >= 0
        assert body["check_duration_ms"] >= 0
        assert len(body["checks"]) == 5
        assert all(check["status"] == "healthy" for check in body["checks"])

        history = client.get("/api/history").json()
        assert history["total_health_checks"] == 1
        assert history["recent_checks"][0]["source"] == "pytest-check"


def test_dashboard_status_and_history_bounds(tmp_path: Path) -> None:
    """GET /api/status aggregates telemetry, analytics, deployments, logs, and history."""
    client, _ = build_test_client(tmp_path, history_limit=3)
    with client:
        for index in range(5):
            resp = client.get(f"/api/status?source=run-{index}")
            assert resp.status_code == 200

        latest = client.get("/api/status?source=final").json()
        assert latest["health"]["status"] == "healthy"
        assert latest["deployment"]["environment"] == "test"
        assert latest["telemetry"]["cpu_cores"] >= 1
        assert latest["telemetry"]["disk_total_gb"] > 0
        assert latest["analytics"]["total_checks"] == 6
        assert latest["analytics"]["uptime_percentage"] == 100.0
        assert len(latest["services"]) == 1
        assert len(latest["recent_deployments"]) >= 1
        assert len(latest["recent_logs"]) >= 1

        metrics = latest["metrics"]
        assert metrics["total_health_checks"] == 6
        assert metrics["history_count"] == 3
        assert metrics["history_limit"] == 3
        assert metrics["recent_checks"][0]["source"] == "final"

        cleared = client.delete("/api/history")
        assert cleared.status_code == 200
        cleared_data = cleared.json()
        assert cleared_data["history_count"] == 0
        assert cleared_data["total_health_checks"] == 0


def test_missing_static_assets_report_degraded(tmp_path: Path) -> None:
    """Missing frontend static files should honestly surface degraded component status."""
    static_dir = tmp_path / "partial_static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<h1>Temp</h1>", encoding="utf-8")

    client, _ = build_test_client(tmp_path, static_dir=static_dir)
    with client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["backend_status"] == "degraded"

        asset_check = next(item for item in data["checks"] if item["name"] == "dashboard_assets")
        assert asset_check["status"] == "degraded"
        assert "styles.css" in asset_check["details"]
        assert "app.js" in asset_check["details"]


def test_format_uptime_ranges() -> None:
    """format_uptime formats seconds, hours, and days cleanly."""
    assert format_uptime(45) == "0m 45s"
    assert format_uptime(3665) == "1h 01m 05s"
    assert format_uptime(90061) == "1d 01h 01m 01s"
