"""Tests for the Mini Agent Orchestrator."""

import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models import TaskStep, StepStatus
from app.orchestrator import execute


# ── Helpers ──────────────────────────────────────────────────────────

def _make_plan(cancel_fails: bool = False) -> list[TaskStep]:
    """Build a two-step plan for testing."""
    cancel = TaskStep(tool="cancel_order", args={"order_id": "9921"})
    email = TaskStep(
        tool="send_email",
        args={"email": "u@example.com", "message": "Cancelled."},
        depends_on=[cancel.id],
    )
    return [cancel, email]


# ── Unit tests: orchestrator ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_orchestrator_success():
    """When cancel_order succeeds, both steps complete."""
    plan = _make_plan()
    with patch("app.tools.random.random", return_value=0.5):  # force success
        results = await execute(plan)

    assert results[0].status == StepStatus.COMPLETED
    assert results[1].status == StepStatus.COMPLETED
    assert "cancelled" in results[0].output.lower()
    assert "sent" in results[1].output.lower()


@pytest.mark.asyncio
async def test_orchestrator_failure_skips_dependents():
    """When cancel_order fails, send_email is skipped."""
    plan = _make_plan()
    with patch("app.tools.random.random", return_value=0.1):  # force failure
        results = await execute(plan)

    assert results[0].status == StepStatus.FAILED
    assert results[1].status == StepStatus.SKIPPED
    assert results[1].error == "Skipped: a dependency failed."


# ── Integration tests: API endpoint ─────────────────────────────────

@pytest.mark.asyncio
async def test_api_success():
    """POST /process returns success when tools succeed."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch("app.tools.random.random", return_value=0.5):
            resp = await client.post("/process", json={
                "input": "Cancel my order #9921 and email me at user@example.com."
            })
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert len(body["plan"]) == 2
    assert len(body["results"]) == 2


@pytest.mark.asyncio
async def test_api_failure_propagation():
    """POST /process returns failure when cancel_order fails."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch("app.tools.random.random", return_value=0.1):
            resp = await client.post("/process", json={
                "input": "Cancel my order #5555 and email me at test@test.com."
            })
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failure"
    assert body["results"][0]["status"] == "failed"
    assert body["results"][1]["status"] == "skipped"


@pytest.mark.asyncio
async def test_api_bad_input():
    """POST /process returns 400 for unparseable input (mock planner)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch.dict("os.environ", {"PLANNER_MODE": "mock"}):
            resp = await client.post("/process", json={"input": "hello world"})
    assert resp.status_code == 400
