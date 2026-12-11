"""Thread-safe SQLite persistence for services, deployments, checks, logs, and settings."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading

from app.config import Settings
from app.schemas import (
    ActivityLogEntry,
    AnalyticsSummary,
    DeploymentCreate,
    DeploymentRecord,
    DeploymentStatus,
    HealthHistoryEntry,
    HealthState,
    LogLevel,
    MonitoredService,
    MonitorSettingsPayload,
    ServiceCreate,
)


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class DatabaseStore:
    """Encapsulates all SQLite queries and schema migrations for DevOpsDock."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._db_path: Path = settings.db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_defaults()

    def close(self) -> None:
        """Close the SQLite connection cleanly."""
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        """Create required database tables if they do not exist."""
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS services (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    environment TEXT NOT NULL DEFAULT 'docker',
                    expected_status INTEGER NOT NULL DEFAULT 200,
                    latency_warn_ms REAL NOT NULL DEFAULT 250.0,
                    is_builtin INTEGER NOT NULL DEFAULT 0,
                    last_status TEXT NOT NULL DEFAULT 'unknown',
                    last_latency_ms REAL,
                    last_http_code INTEGER,
                    last_checked_at TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS health_checks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_id INTEGER REFERENCES services(id) ON DELETE CASCADE,
                    service_name TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL,
                    response_time_ms REAL NOT NULL,
                    http_status INTEGER,
                    details TEXT
                );

                CREATE TABLE IF NOT EXISTS deployments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    image_tag TEXT NOT NULL,
                    commit_sha TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    deployed_by TEXT NOT NULL DEFAULT 'kshitij',
                    notes TEXT NOT NULL DEFAULT '',
                    deployed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    level TEXT NOT NULL,
                    category TEXT NOT NULL,
                    service_name TEXT NOT NULL,
                    message TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS monitor_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    latency_warn_ms REAL NOT NULL,
                    probe_timeout_sec REAL NOT NULL
                );
                """
            )
            self._conn.commit()

    def _seed_defaults(self) -> None:
        """Populate initial built-in service, deployment, and threshold settings once."""
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()

            settings_row = cur.execute("SELECT id FROM monitor_settings WHERE id = 1").fetchone()
            if settings_row is None:
                cur.execute(
                    "INSERT INTO monitor_settings (id, latency_warn_ms, probe_timeout_sec) VALUES (1, ?, ?)",
                    (self._settings.latency_warn_ms, self._settings.probe_timeout_sec),
                )

            service_count = cur.execute("SELECT COUNT(*) FROM services").fetchone()[0]
            if service_count == 0:
                cur.execute(
                    """
                    INSERT INTO services (
                        name, url, environment, expected_status, latency_warn_ms,
                        is_builtin, last_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"{self._settings.app_name} Core",
                        "self://internal",
                        self._settings.app_env,
                        200,
                        self._settings.latency_warn_ms,
                        1,
                        "healthy",
                        now,
                    ),
                )
                if self._settings.sample_service_url:
                    cur.execute(
                        """
                        INSERT INTO services (
                            name, url, environment, expected_status, latency_warn_ms,
                            is_builtin, last_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "OrderFlow Microservice",
                            self._settings.sample_service_url,
                            self._settings.app_env,
                            200,
                            self._settings.latency_warn_ms,
                            0,
                            "unknown",
                            now,
                        ),
                    )
            elif self._settings.sample_service_url:
                existing_sample = cur.execute(
                    "SELECT id FROM services WHERE url = ?",
                    (self._settings.sample_service_url,),
                ).fetchone()
                if existing_sample is None:
                    cur.execute(
                        """
                        INSERT INTO services (
                            name, url, environment, expected_status, latency_warn_ms,
                            is_builtin, last_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "OrderFlow Microservice",
                            self._settings.sample_service_url,
                            self._settings.app_env,
                            200,
                            self._settings.latency_warn_ms,
                            0,
                            "unknown",
                            now,
                        ),
                    )

            deploy_count = cur.execute("SELECT COUNT(*) FROM deployments").fetchone()[0]
            if deploy_count == 0:
                cur.execute(
                    """
                    INSERT INTO deployments (
                        service_name, version, environment, image_tag, commit_sha,
                        status, deployed_by, notes, deployed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self._settings.app_name,
                        self._settings.app_version,
                        self._settings.app_env,
                        f"devopsdock:{self._settings.app_version}",
                        "local-build",
                        "deployed",
                        "system",
                        "Initial container platform deployment",
                        now,
                    ),
                )
                if self._settings.sample_service_url:
                    cur.execute(
                        """
                        INSERT INTO deployments (
                            service_name, version, environment, image_tag, commit_sha,
                            status, deployed_by, notes, deployed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "OrderFlow Microservice",
                            "1.0.0",
                            self._settings.app_env,
                            "devopsdock-sample:1.0.0",
                            "local-build",
                            "deployed",
                            "system",
                            "Companion microservice deployed via Docker Compose",
                            now,
                        ),
                    )

            log_count = cur.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0]
            if log_count == 0:
                cur.execute(
                    """
                    INSERT INTO activity_logs (timestamp, level, category, service_name, message)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        "INFO",
                        "system",
                        self._settings.app_name,
                        f"Initialized {self._settings.app_name} v{self._settings.app_version} ({self._settings.app_env}).",
                    ),
                )

            self._conn.commit()

    def get_monitor_settings(self) -> MonitorSettingsPayload:
        """Return persisted alert threshold settings."""
        with self._lock:
            row = self._conn.execute(
                "SELECT latency_warn_ms, probe_timeout_sec FROM monitor_settings WHERE id = 1"
            ).fetchone()
        return MonitorSettingsPayload(
            latency_warn_ms=float(row["latency_warn_ms"]),
            probe_timeout_sec=float(row["probe_timeout_sec"]),
        )

    def update_monitor_settings(self, payload: MonitorSettingsPayload) -> MonitorSettingsPayload:
        """Update persisted alert threshold settings and log the change."""
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                "UPDATE monitor_settings SET latency_warn_ms = ?, probe_timeout_sec = ? WHERE id = 1",
                (payload.latency_warn_ms, payload.probe_timeout_sec),
            )
            self._conn.execute(
                "UPDATE services SET latency_warn_ms = ? WHERE is_builtin = 1",
                (payload.latency_warn_ms,),
            )
            self._conn.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    "INFO",
                    "system",
                    self._settings.app_name,
                    f"Updated thresholds: warn > {payload.latency_warn_ms:.0f} ms, timeout = {payload.probe_timeout_sec:.1f} s.",
                ),
            )
            self._conn.commit()
        return payload

    @staticmethod
    def _row_to_service(row: sqlite3.Row) -> MonitoredService:
        return MonitoredService(
            id=int(row["id"]),
            name=row["name"],
            url=row["url"],
            environment=row["environment"],
            expected_status=int(row["expected_status"]),
            latency_warn_ms=float(row["latency_warn_ms"]),
            is_builtin=bool(row["is_builtin"]),
            last_status=row["last_status"],
            last_latency_ms=row["last_latency_ms"],
            last_http_code=row["last_http_code"],
            last_checked_at=row["last_checked_at"],
            last_error=row["last_error"],
            created_at=row["created_at"],
        )

    def list_services(self) -> list[MonitoredService]:
        """List all monitored services ordered with built-in service first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM services ORDER BY is_builtin DESC, id ASC"
            ).fetchall()
        return [self._row_to_service(r) for r in rows]

    def get_service(self, service_id: int) -> MonitoredService | None:
        """Retrieve a single service by ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM services WHERE id = ?", (service_id,)
            ).fetchone()
        return self._row_to_service(row) if row else None

    def get_builtin_service_id(self) -> int | None:
        """Retrieve the ID of the built-in DevOpsDock Core service."""
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM services WHERE is_builtin = 1 ORDER BY id ASC LIMIT 1"
            ).fetchone()
        return int(row["id"]) if row else None

    def create_service(self, payload: ServiceCreate) -> MonitoredService:
        """Register a new external/container service to monitor."""
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                INSERT INTO services (
                    name, url, environment, expected_status, latency_warn_ms,
                    is_builtin, last_status, created_at
                ) VALUES (?, ?, ?, ?, ?, 0, 'unknown', ?)
                """,
                (
                    payload.name.strip(),
                    payload.url.strip(),
                    payload.environment.strip(),
                    payload.expected_status,
                    payload.latency_warn_ms,
                    now,
                ),
            )
            service_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    "INFO",
                    "service",
                    payload.name.strip(),
                    f"Registered service endpoint {payload.url.strip()} ({payload.environment.strip()}).",
                ),
            )
            self._conn.commit()
            row = cur.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        return self._row_to_service(row)

    def delete_service(self, service_id: int) -> tuple[bool, str]:
        """Delete a non-builtin service by ID."""
        now = utc_now_iso()
        with self._lock:
            row = self._conn.execute(
                "SELECT name, is_builtin FROM services WHERE id = ?", (service_id,)
            ).fetchone()
            if row is None:
                return False, "Service not found."
            if int(row["is_builtin"]) == 1:
                return False, "Built-in core service cannot be removed."

            self._conn.execute("DELETE FROM services WHERE id = ?", (service_id,))
            self._conn.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    "INFO",
                    "service",
                    row["name"],
                    f"Removed monitored service '{row['name']}'.",
                ),
            )
            self._conn.commit()
        return True, "Service removed."

    def update_service_probe_result(
        self,
        *,
        service_id: int,
        status: HealthState,
        latency_ms: float,
        http_code: int | None,
        checked_at: str,
        error: str | None,
    ) -> MonitoredService | None:
        """Update service probe state and generate incident alerts on status transitions."""
        with self._lock:
            prev = self._conn.execute(
                "SELECT name, last_status FROM services WHERE id = ?", (service_id,)
            ).fetchone()
            if prev is None:
                return None

            prev_status = prev["last_status"]
            service_name = prev["name"]

            self._conn.execute(
                """
                UPDATE services
                SET last_status = ?, last_latency_ms = ?, last_http_code = ?,
                    last_checked_at = ?, last_error = ?
                WHERE id = ?
                """,
                (status, latency_ms, http_code, checked_at, error, service_id),
            )

            # Log incident alert when transitioning into degraded/offline or recovering.
            if status == "offline" and prev_status != "offline":
                self._conn.execute(
                    "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                    (
                        checked_at,
                        "ERROR",
                        "alert",
                        service_name,
                        f"Service offline: {error or 'unresponsive endpoint'}.",
                    ),
                )
            elif status == "degraded" and prev_status != "degraded":
                self._conn.execute(
                    "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                    (
                        checked_at,
                        "WARN",
                        "alert",
                        service_name,
                        f"Service degraded ({latency_ms:.1f} ms): {error or 'performance/health warning'}.",
                    ),
                )
            elif status == "healthy" and prev_status in {"offline", "degraded"}:
                self._conn.execute(
                    "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                    (
                        checked_at,
                        "INFO",
                        "alert",
                        service_name,
                        f"Service recovered and is healthy ({latency_ms:.1f} ms).",
                    ),
                )

            self._conn.commit()
            row = self._conn.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        return self._row_to_service(row) if row else None

    def record_health_check(
        self,
        *,
        service_id: int | None,
        service_name: str,
        timestamp: str,
        status: HealthState,
        source: str,
        response_time_ms: float,
        http_status: int | None = 200,
        details: str | None = None,
    ) -> int:
        """Persist a health-check entry in SQLite."""
        clean_source = (source or "api").strip()[:32] or "api"
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                INSERT INTO health_checks (
                    service_id, service_name, timestamp, status, source,
                    response_time_ms, http_status, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    service_id,
                    service_name,
                    timestamp,
                    status,
                    clean_source,
                    response_time_ms,
                    http_status,
                    details,
                ),
            )
            check_id = int(cur.lastrowid)
            self._conn.commit()
        return check_id

    @staticmethod
    def _row_to_check(row: sqlite3.Row) -> HealthHistoryEntry:
        return HealthHistoryEntry(
            id=int(row["id"]),
            service_id=row["service_id"],
            service_name=row["service_name"],
            timestamp=row["timestamp"],
            status=row["status"],
            source=row["source"],
            response_time_ms=float(row["response_time_ms"]),
            http_status=row["http_status"],
            details=row["details"],
        )

    def get_recent_checks(self, limit: int | None = None) -> tuple[int, list[HealthHistoryEntry]]:
        """Return total check count and most recent checks newest-first."""
        max_rows = limit if limit is not None else self._settings.history_limit
        with self._lock:
            total = int(self._conn.execute("SELECT COUNT(*) FROM health_checks").fetchone()[0])
            rows = self._conn.execute(
                "SELECT * FROM health_checks ORDER BY id DESC LIMIT ?", (max_rows,)
            ).fetchall()
        return total, [self._row_to_check(r) for r in rows]

    def clear_health_history(self) -> int:
        """Delete stored check entries and log the action."""
        now = utc_now_iso()
        with self._lock:
            deleted = self._conn.execute("SELECT COUNT(*) FROM health_checks").fetchone()[0]
            self._conn.execute("DELETE FROM health_checks")
            self._conn.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    "INFO",
                    "system",
                    self._settings.app_name,
                    f"Cleared {deleted} historical health-check records.",
                ),
            )
            self._conn.commit()
        return int(deleted)

    def get_analytics(self, series_limit: int = 20) -> AnalyticsSummary:
        """Calculate uptime percentage, latency stats, and chronological chart series."""
        with self._lock:
            agg = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'healthy' THEN 1 ELSE 0 END) AS healthy_cnt,
                    SUM(CASE WHEN status = 'degraded' THEN 1 ELSE 0 END) AS degraded_cnt,
                    SUM(CASE WHEN status = 'offline' THEN 1 ELSE 0 END) AS offline_cnt,
                    AVG(response_time_ms) AS avg_ms,
                    MIN(response_time_ms) AS min_ms,
                    MAX(response_time_ms) AS max_ms
                FROM health_checks
                """
            ).fetchone()
            series_rows = self._conn.execute(
                "SELECT * FROM health_checks ORDER BY id DESC LIMIT ?", (series_limit,)
            ).fetchall()

        total = int(agg["total"] or 0)
        healthy_cnt = int(agg["healthy_cnt"] or 0)
        degraded_cnt = int(agg["degraded_cnt"] or 0)
        offline_cnt = int(agg["offline_cnt"] or 0)
        uptime_pct = round((healthy_cnt / total) * 100.0, 2) if total > 0 else 100.0

        chronological = [self._row_to_check(r) for r in reversed(series_rows)]
        return AnalyticsSummary(
            total_checks=total,
            uptime_percentage=uptime_pct,
            avg_latency_ms=round(float(agg["avg_ms"] or 0.0), 2),
            min_latency_ms=round(float(agg["min_ms"] or 0.0), 2),
            max_latency_ms=round(float(agg["max_ms"] or 0.0), 2),
            healthy_count=healthy_cnt,
            degraded_count=degraded_cnt,
            offline_count=offline_cnt,
            latency_series=chronological,
        )

    @staticmethod
    def _row_to_deployment(row: sqlite3.Row) -> DeploymentRecord:
        return DeploymentRecord(
            id=int(row["id"]),
            service_name=row["service_name"],
            version=row["version"],
            environment=row["environment"],
            image_tag=row["image_tag"],
            commit_sha=row["commit_sha"],
            status=row["status"],
            deployed_by=row["deployed_by"],
            notes=row["notes"],
            deployed_at=row["deployed_at"],
        )

    def list_deployments(self, limit: int = 30) -> list[DeploymentRecord]:
        """List recent deployment history newest-first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM deployments ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_deployment(r) for r in rows]

    def create_deployment(self, payload: DeploymentCreate) -> DeploymentRecord:
        """Record a new deployment event and log it to activity_logs."""
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                INSERT INTO deployments (
                    service_name, version, environment, image_tag, commit_sha,
                    status, deployed_by, notes, deployed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.service_name.strip(),
                    payload.version.strip(),
                    payload.environment.strip(),
                    payload.image_tag.strip(),
                    payload.commit_sha.strip(),
                    payload.status,
                    payload.deployed_by.strip(),
                    payload.notes.strip(),
                    now,
                ),
            )
            deploy_id = int(cur.lastrowid)
            level: LogLevel = "ERROR" if payload.status == "failed" else "INFO"
            cur.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    level,
                    "deployment",
                    payload.service_name.strip(),
                    f"Deployment {payload.version.strip()} ({payload.environment.strip()}) -> {payload.status}.",
                ),
            )
            self._conn.commit()
            row = cur.execute("SELECT * FROM deployments WHERE id = ?", (deploy_id,)).fetchone()
        return self._row_to_deployment(row)

    def rollback_deployment(self, deployment_id: int) -> DeploymentRecord | None:
        """Create a rolled_back deployment entry referencing an earlier release."""
        now = utc_now_iso()
        with self._lock:
            target = self._conn.execute(
                "SELECT * FROM deployments WHERE id = ?", (deployment_id,)
            ).fetchone()
            if target is None:
                return None

            cur = self._conn.cursor()
            status: DeploymentStatus = "rolled_back"
            notes = f"Rolled back to release #{deployment_id} ({target['version']})"
            cur.execute(
                """
                INSERT INTO deployments (
                    service_name, version, environment, image_tag, commit_sha,
                    status, deployed_by, notes, deployed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target["service_name"],
                    target["version"],
                    target["environment"],
                    target["image_tag"],
                    target["commit_sha"],
                    status,
                    target["deployed_by"],
                    notes,
                    now,
                ),
            )
            new_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (
                    now,
                    "WARN",
                    "deployment",
                    target["service_name"],
                    f"Triggered rollback to {target['version']} ({target['image_tag']}).",
                ),
            )
            self._conn.commit()
            row = cur.execute("SELECT * FROM deployments WHERE id = ?", (new_id,)).fetchone()
        return self._row_to_deployment(row)

    def add_log(
        self,
        *,
        level: LogLevel,
        category: str,
        service_name: str,
        message: str,
    ) -> ActivityLogEntry:
        """Insert a structured activity or incident log record."""
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                "INSERT INTO activity_logs (timestamp, level, category, service_name, message) VALUES (?, ?, ?, ?, ?)",
                (now, level, category, service_name, message),
            )
            log_id = int(cur.lastrowid)
            self._conn.commit()
            row = cur.execute("SELECT * FROM activity_logs WHERE id = ?", (log_id,)).fetchone()
        return ActivityLogEntry(
            id=int(row["id"]),
            timestamp=row["timestamp"],
            level=row["level"],
            category=row["category"],
            service_name=row["service_name"],
            message=row["message"],
        )

    def list_logs(self, *, level: str = "ALL", limit: int = 50) -> list[ActivityLogEntry]:
        """Retrieve filtered activity and incident alert logs newest-first."""
        normalized = level.upper()
        with self._lock:
            if normalized in {"INFO", "WARN", "ERROR"}:
                rows = self._conn.execute(
                    "SELECT * FROM activity_logs WHERE level = ? ORDER BY id DESC LIMIT ?",
                    (normalized, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            ActivityLogEntry(
                id=int(r["id"]),
                timestamp=r["timestamp"],
                level=r["level"],
                category=r["category"],
                service_name=r["service_name"],
                message=r["message"],
            )
            for r in rows
        ]
