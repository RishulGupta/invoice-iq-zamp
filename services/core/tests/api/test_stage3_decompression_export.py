"""Test Stage 3 Task Decompression and ERP Export endpoints."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_erp_export_batch() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Service principal / anonymous viewer in test
        res = await client.get("/v1/invoices/export-batch?org_id=00000000-0000-0000-0000-000000000001")
        assert res.status_code == 200
        assert "Invoice_ID,Invoice_Number,Vendor_Name" in res.text
