"""Lightweight OrderFlow companion microservice monitored by DevOpsDock."""

import asyncio
from datetime import datetime, timezone
import time

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class SimulationState(BaseModel):
    """In-memory fault-injection controls for live portfolio demos."""

    healthy: bool = True
    delay_ms: int = 0


def create_sample_app() -> FastAPI:
    """Create the OrderFlow sample microservice FastAPI instance."""
    started_monotonic = time.monotonic()
    state = SimulationState()

    sample_app = FastAPI(
        title="OrderFlow Microservice",
        description="Companion containerized service monitored by DevOpsDock",
        version="1.0.0",
    )
    sample_app.state.sim = state

    @sample_app.get("/")
    def root() -> dict[str, object]:
        return {
            "service": "OrderFlow Microservice",
            "version": "1.0.0",
            "status": "healthy" if state.healthy else "unhealthy",
            "delay_ms": state.delay_ms,
            "uptime_seconds": round(time.monotonic() - started_monotonic, 2),
            "endpoints": ["/health", "/api/orders", "/simulate"],
        }

    @sample_app.get("/health")
    async def health() -> JSONResponse:
        if state.delay_ms > 0:
            await asyncio.sleep(state.delay_ms / 1000.0)

        payload = {
            "service": "OrderFlow Microservice",
            "version": "1.0.0",
            "status": "healthy" if state.healthy else "unhealthy",
            "delay_ms": state.delay_ms,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        code = 200 if state.healthy else 503
        return JSONResponse(status_code=code, content=payload)

    @sample_app.get("/api/orders")
    def list_orders() -> dict[str, object]:
        return {
            "service": "OrderFlow Microservice",
            "orders": [
                {"order_id": "ORD-1001", "item": "Cloud Node Pack", "status": "shipped"},
                {"order_id": "ORD-1002", "item": "Container Registry Pro", "status": "processing"},
                {"order_id": "ORD-1003", "item": "CI Runner Add-on", "status": "delivered"},
            ],
        }

    @sample_app.post("/simulate")
    def configure_simulation(
        healthy: bool = Query(default=True),
        delay_ms: int = Query(default=0, ge=0, le=3000),
    ) -> SimulationState:
        """Toggle healthy/unhealthy or artificial latency for alert demonstrations."""
        state.healthy = healthy
        state.delay_ms = delay_ms
        return state

    return sample_app


app = create_sample_app()
