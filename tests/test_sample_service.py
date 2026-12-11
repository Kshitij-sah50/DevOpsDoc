"""Tests for the companion OrderFlow sample microservice."""

from fastapi.testclient import TestClient

from sample_service.main import create_sample_app


def test_sample_service_endpoints_and_fault_simulation() -> None:
    """OrderFlow exposes orders, health, and fault/latency simulation controls."""
    client = TestClient(create_sample_app())

    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["service"] == "OrderFlow Microservice"

    orders = client.get("/api/orders")
    assert orders.status_code == 200
    assert len(orders.json()["orders"]) == 3

    healthy = client.get("/health")
    assert healthy.status_code == 200
    assert healthy.json()["status"] == "healthy"

    # Toggle unhealthy -> returns 503
    sim_down = client.post("/simulate?healthy=false&delay_ms=0")
    assert sim_down.status_code == 200
    unhealthy = client.get("/health")
    assert unhealthy.status_code == 503
    assert unhealthy.json()["status"] == "unhealthy"

    # Restore healthy with short delay -> returns 200
    sim_up = client.post("/simulate?healthy=true&delay_ms=20")
    assert sim_up.status_code == 200
    restored = client.get("/health")
    assert restored.status_code == 200
    assert restored.json()["delay_ms"] == 20
