"""Tests for multi-service HTTP probing, SQLite persistence, deployments, alerts, and reports."""

import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import threading

from tests.test_api import build_test_client


class _ToggleTargetState:
    status_code: int = 200


class _TargetHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        code = _ToggleTargetState.status_code
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        body = json.dumps({"ok": code == 200}).encode("utf-8")
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _start_target_server() -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _TargetHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_service_registration_probing_alerts_and_removal(tmp_path: Path) -> None:
    """Registering a live HTTP service probes it, triggers outage/recovery alerts, and deletes cleanly."""
    _ToggleTargetState.status_code = 200
    server, port = _start_target_server()
    client, _ = build_test_client(tmp_path)

    try:
        with client:
            # Built-in service cannot be removed
            builtin_id = client.get("/api/services").json()[0]["id"]
            del_builtin = client.delete(f"/api/services/{builtin_id}")
            assert del_builtin.status_code == 400

            # Invalid URL validation
            bad = client.post(
                "/api/services",
                json={"name": "Bad Service", "url": "ftp://invalid.local/health"},
            )
            assert bad.status_code == 422

            # Register real local HTTP target
            created = client.post(
                "/api/services",
                json={
                    "name": "Local Echo API",
                    "url": f"http://127.0.0.1:{port}/health",
                    "environment": "local",
                    "expected_status": 200,
                    "latency_warn_ms": 500,
                },
            )
            assert created.status_code == 201
            svc = created.json()
            assert svc["last_status"] == "healthy"
            assert svc["last_http_code"] == 200
            svc_id = svc["id"]

            # Flip target to HTTP 503 -> triggers offline status and ERROR alert log
            _ToggleTargetState.status_code = 503
            failed_probe = client.post(f"/api/services/{svc_id}/check")
            assert failed_probe.status_code == 200
            assert failed_probe.json()["last_status"] == "offline"

            err_logs = client.get("/api/logs?level=ERROR").json()
            assert any(
                item["category"] == "alert" and item["service_name"] == "Local Echo API"
                for item in err_logs
            )

            # Recover target to HTTP 200 -> triggers INFO recovery log
            _ToggleTargetState.status_code = 200
            check_all = client.post("/api/services/check-all")
            assert check_all.status_code == 200
            recovered = next(item for item in check_all.json() if item["id"] == svc_id)
            assert recovered["last_status"] == "healthy"

            info_logs = client.get("/api/logs?level=INFO").json()
            assert any(
                "recovered" in item["message"].lower() and item["service_name"] == "Local Echo API"
                for item in info_logs
            )

            # Remove custom service
            removed = client.delete(f"/api/services/{svc_id}")
            assert removed.status_code == 200
            assert len(client.get("/api/services").json()) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_deployments_rollback_settings_and_sqlite_persistence(tmp_path: Path) -> None:
    """Deployments, rollbacks, and threshold updates persist across app restarts."""
    client1, db_path = build_test_client(tmp_path)
    with client1:
        dep_resp = client1.post(
            "/api/deployments",
            json={
                "service_name": "OrderFlow Microservice",
                "version": "1.2.0",
                "environment": "staging",
                "image_tag": "devopsdock-sample:1.2.0",
                "commit_sha": "abc1234",
                "status": "deployed",
                "deployed_by": "kshitij",
                "notes": "Added order endpoints",
            },
        )
        assert dep_resp.status_code == 201
        dep_id = dep_resp.json()["id"]

        rb_resp = client1.post(f"/api/deployments/{dep_id}/rollback")
        assert rb_resp.status_code == 201
        assert rb_resp.json()["status"] == "rolled_back"

        missing_rb = client1.post("/api/deployments/9999/rollback")
        assert missing_rb.status_code == 404

        settings_resp = client1.put(
            "/api/settings",
            json={"latency_warn_ms": 400.0, "probe_timeout_sec": 4.5},
        )
        assert settings_resp.status_code == 200

    # Recreate a brand-new FastAPI app pointing at the same SQLite DB file
    client2, _ = build_test_client(tmp_path)
    assert db_path.is_file()
    with client2:
        deployments = client2.get("/api/deployments").json()
        assert any(d["version"] == "1.2.0" and d["status"] == "rolled_back" for d in deployments)

        persisted_settings = client2.get("/api/settings").json()
        assert persisted_settings["latency_warn_ms"] == 400.0
        assert persisted_settings["probe_timeout_sec"] == 4.5


def test_report_exports_json_and_csv(tmp_path: Path) -> None:
    """GET /api/report exports valid downloadable JSON and CSV summaries."""
    client, _ = build_test_client(tmp_path)
    with client:
        client.get("/api/status?source=export-test")

        json_resp = client.get("/api/report?format=json")
        assert json_resp.status_code == 200
        assert "devopsdock-report.json" in json_resp.headers["content-disposition"]
        parsed = json.loads(json_resp.text)
        assert parsed["app_name"] == "DevOpsDock"
        assert parsed["total_checks"] >= 1
        assert len(parsed["services"]) >= 1

        csv_resp = client.get("/api/report?format=csv")
        assert csv_resp.status_code == 200
        assert "devopsdock-health-report.csv" in csv_resp.headers["content-disposition"]
        rows = list(csv.reader(io.StringIO(csv_resp.text)))
        assert rows[0] == [
            "id",
            "timestamp",
            "service_name",
            "status",
            "source",
            "response_time_ms",
            "http_status",
            "details",
        ]
        assert len(rows) >= 2
