from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.api import demo
from app.api.auth import sign
from app.config import get_settings
from app.main import create_app
from app.orchestrator import worker


@pytest.mark.parametrize("status", ["running", "waiting", None])
async def test_only_signed_public_running_items_advance(monkeypatch, status):
    settings = get_settings().model_copy(update={"invoiceiq_request_driven": True})
    monkeypatch.setattr(demo, "get_settings", lambda: settings)
    app = create_app(settings)
    run_id = uuid4()
    path = f"/v1/demo/runs/{run_id}/advance"
    step = AsyncMock(return_value=True)
    monkeypatch.setattr(worker, "advance_run", step)

    @asynccontextmanager
    async def connection():
        yield object()

    async def public_run(_conn, query, params):
        assert "public_demo" in query
        assert params == (demo.ORG_ID, run_id)
        return {"status": status, "invoice_id": None} if status else None

    monkeypatch.setattr(demo, "connection", connection)
    monkeypatch.setattr(demo, "one", public_run)
    monkeypatch.setattr(demo, "all_", AsyncMock(return_value=[]))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        unsigned = await client.post(path)
        assert unsigned.status_code == 401
        step.assert_not_awaited()
        response = await client.post(
            path, headers={"x-invoice-signature": sign("POST", path, b"", settings.core_hmac_secret)}
        )
    assert response.status_code == (200 if status else 404)
    if status == "running":
        step.assert_awaited_once_with(str(run_id))
    else:
        step.assert_not_awaited()
