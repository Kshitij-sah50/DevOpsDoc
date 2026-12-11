# DevOpsDock

**Build. Containerize. Deploy. Monitor.**

DevOpsDock is a Docker-based multi-service deployment and monitoring platform built as an MCA Cloud Computing and DevOps portfolio project. It combines a FastAPI backend, a SQLite persistence layer, a companion microservice container, a rich tabbed web dashboard with pure-SVG analytics, Docker Compose orchestration, automated `pytest` tests, and a GitHub Actions CI/CD pipeline.

---

## Key Features

- **Multi-Service Health Monitor:** Continuously monitors `DevOpsDock Core` plus registered HTTP services and containers (automatically wired to the companion `OrderFlow Microservice` in Docker Compose). Supports adding, searching, filtering, live pinging, and removing custom endpoints.
- **Persistent Deployment & Release Tracker:** Records deployments (service, version, environment, Docker image tag, commit SHA, release notes) in SQLite backed by a Docker named volume (`devopsdock_data`) and supports one-click rollback logging.
- **Visual Latency Analytics & Resource Telemetry:** Renders a pure-SVG response-latency trend chart with warning threshold markers, uptime percentage calculation, status breakdown bars, and cross-platform CPU/RAM/Disk telemetry without external monitoring stacks.
- **Incident Alerts, Activity Logs & Report Export:** Automatically raises `WARN` (high latency) and `ERROR` (service offline) alerts on status transitions, logs recoveries, lets you customize warning/timeout thresholds, and exports downloadable **JSON** and **CSV** reports.
- **Responsive Dark & Light Dashboard:** Zero-external-dependency HTML/CSS/JavaScript UI with Dark/Light theme persistence, manual **Refresh All**, optional **10-second Auto-Refresh**, and one-click copyable Docker commands.
- **Multi-Container Docker Compose & GitHub Actions CI:** Orchestrates `devopsdock` + `sample-service` with health checks, non-root `appuser` containers, and automated CI testing + live multi-container HTTP smoke tests.

---

## Architecture

```text
Developer ──▶ GitHub ──▶ GitHub Actions (pytest + Compose build + HTTP smoke test)

User Browser ──▶ Web Dashboard (HTML/CSS/JS) ──▶ DevOpsDock FastAPI (:8000) ──▶ SQLite (/app/data)
                                                          │
                                                          ▼ (Docker bridge network)
                                                OrderFlow Microservice (:8001)
```

---

## Project Structure

```text
DevOpsDock/
├── .github/
│   └── workflows/
│       └── ci.yml                  # Pytest + multi-container Docker Compose smoke test
├── app/
│   ├── __init__.py
│   ├── config.py                   # Environment-driven non-secret settings
│   ├── database.py                 # Thread-safe SQLite store (services, deployments, checks, logs)
│   ├── main.py                     # FastAPI app factory, lifespan, REST & static endpoints
│   ├── monitor.py                  # Async HTTP probing, analytics, and JSON/CSV exports
│   ├── schemas.py                  # Pydantic v2 schemas
│   └── telemetry.py                # Cross-platform CPU, memory, and disk usage collector
├── sample_service/
│   ├── __init__.py
│   ├── Dockerfile                  # Non-root container for companion microservice
│   └── main.py                     # OrderFlow Microservice (/health, /api/orders, /simulate)
├── static/
│   ├── app.js                      # Tabbed UI, SVG chart, theme toggle, CRUD actions
│   ├── index.html                  # Dashboard UI layout
│   └── styles.css                  # Dark/Light theme styling and responsive grids
├── tests/
│   ├── __init__.py
│   ├── test_api.py                 # Core health, status, history, and asset degradation tests
│   ├── test_features.py            # Multi-service probing, SQLite persistence, deployments, exports
│   └── test_sample_service.py      # OrderFlow microservice and fault simulation tests
├── .dockerignore
├── .env.example
├── .gitignore
├── docker-compose.yml              # Orchestrates devopsdock + sample-service + volume + network
├── Dockerfile                      # Non-root Python 3.12 container for DevOpsDock
├── pytest.ini
├── README.md
├── requirements.txt
└── requirements-dev.txt
```

---

## Quick Start

### Option 1: Multi-Container Stack with Docker Compose (Recommended)

From `DevOpsDock/`:

```powershell
docker compose up -d --build
```

Open in your browser:
- **DevOpsDock Dashboard:** [http://localhost:8000](http://localhost:8000)
- **Interactive API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **OrderFlow Microservice:** [http://localhost:8001](http://localhost:8001)

Useful Compose commands:

```powershell
# Inspect container statuses and health checks
docker compose ps

# Follow container logs
docker compose logs -f

# Stop containers (keeps SQLite data volume)
docker compose down

# Stop containers and remove persisted SQLite volume
docker compose down -v
```

### Live Alert & Fault-Simulation Demo

While Docker Compose is running, simulate slow latency or downtime on `OrderFlow Microservice` and click **Refresh All** (or enable **Auto: 10s**) in DevOpsDock:

```bash
# Trigger high latency (> 250 ms) -> Degraded + WARN alert
curl -X POST "http://localhost:8001/simulate?healthy=true&delay_ms=450"

# Trigger HTTP 503 outage -> Offline + ERROR alert
curl -X POST "http://localhost:8001/simulate?healthy=false&delay_ms=0"

# Restore normal operation -> Healthy + Recovery INFO log
curl -X POST "http://localhost:8001/simulate?healthy=true&delay_ms=0"
```

### Option 2: Run Locally Without Docker

Terminal 1 (DevOpsDock dashboard):
```powershell
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Optional Terminal 2 (OrderFlow sample microservice — register `http://127.0.0.1:8001/health` in the **Services Monitor** tab using **Sample Preset**):
```powershell
uvicorn sample_service.main:app --reload --host 127.0.0.1 --port 8001
```

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Serves the DevOpsDock web dashboard. |
| `GET` | `/health` | Lightweight liveness probe for Docker `HEALTHCHECK`. |
| `GET` | `/api/health` | Core component diagnostics (`api_server`, `sqlite_storage`, `dashboard_assets`, `runtime_environment`). |
| `GET` | `/api/status` | Combined dashboard payload (health, telemetry, services, analytics, deployments, logs, settings). |
| `GET` / `POST` | `/api/services` | List or register monitored HTTP services. |
| `POST` | `/api/services/check-all` | Concurrently probe all monitored services. |
| `POST` | `/api/services/{id}/check` | Immediately probe a single service. |
| `DELETE` | `/api/services/{id}` | Remove a custom registered service. |
| `GET` / `POST` | `/api/deployments` | List or log release deployments. |
| `POST` | `/api/deployments/{id}/rollback` | Record a rollback referencing an earlier deployment. |
| `GET` | `/api/logs` | Retrieve filterable activity and incident alerts (`?level=ALL\|INFO\|WARN\|ERROR`). |
| `GET` / `PUT` | `/api/settings` | Read or update global latency warning and timeout thresholds. |
| `DELETE` | `/api/history` | Clear stored health check history. |
| `GET` | `/api/report` | Download monitoring snapshot (`?format=json\|csv`). |

---

## Automated Tests

```powershell
pytest -v
```

The test suite verifies dashboard static assets, component degradation detection, real HTTP multi-service probing and alert transitions, SQLite persistence across restarts, deployment rollbacks, JSON/CSV report exports, and the companion OrderFlow microservice.

---

## Scope & Security Notes

- **Scope Discipline:** Keeps infrastructure clean and beginner-friendly using Python, FastAPI, SQLite, HTML/CSS/JS, Docker Compose, and GitHub Actions without Nginx, Prometheus, Grafana, cAdvisor, Kubernetes, or Cloud VM setups.
- **Security:** No credentials or secrets are committed; `.gitignore` excludes `.env` and `data/*.db`, and both Docker images run as a non-root `appuser`.
