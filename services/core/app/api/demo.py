"""Signed web bridge for the shared synthetic demo organization."""

import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.config import get_settings
from app.db.pool import connection
from app.demo.corpus.catalog import ORG_ID
from app.repo.sql import all_, one, val
from app.repo.storage import upload_object

from .auth import Principal, service_only
from .envelope import ApiError, ok
from .routes import IngestBody, _over_limit, ingest_document, validate_document

router = APIRouter(prefix="/v1/demo", dependencies=[Depends(service_only)])

RUNS = """
select r.id, r.run_number, r.status, r.current_stage as stage, r.started_at,
       r.invoice_id, d.original_filename as filename, i.invoice_number, i.currency, i.total,
       v.display_name as vendor, po.po_number, m.verdict as match_verdict, m.expected_total,
       e.type as exception_type, e.reason, rec.action, rec.pay_amount, rec.hold_amount,
       post.external_id as bill_id
from pipeline_runs r
join orgs o on o.id = r.org_id and o.is_demo
join documents d on d.id = r.document_id and d.org_id = r.org_id
left join invoices i on i.id = r.invoice_id and i.org_id = r.org_id
left join vendors v on v.id = i.vendor_id and v.org_id = r.org_id
left join purchase_orders po on po.id = i.po_id and po.org_id = r.org_id
left join match_results m on m.invoice_id = i.id
left join exceptions e on e.id = r.wait_exception_id and e.org_id = r.org_id
left join recommendations rec on rec.exception_id = e.id
left join lateral (
    select external_id from erp_postings
    where org_id = r.org_id and invoice_id = i.id and status = 'posted'
    order by posted_at desc limit 1
) post on true
where r.org_id = %s and d.source_meta @> '{"public_demo": true}'::jsonb
"""


@router.get("/runs")
async def history():
    async with connection() as conn:
        if not await val(conn, "select is_demo from orgs where id = %s", (ORG_ID,)):
            raise ApiError("DB_UNAVAILABLE", "Demo procurement data has not been seeded")
        runs = await all_(conn, RUNS + " order by r.started_at desc, r.id desc limit 50", (ORG_ID,))
    return ok({"runs": runs})


@router.get("/runs/{run_id}")
async def detail(run_id: UUID):
    async with connection() as conn:
        run = await one(conn, RUNS + " and r.id = %s", (ORG_ID, run_id))
        if run is None:
            raise ApiError("NOT_FOUND", "Run not found")
        events = await all_(
            conn,
            "select stage, status, summary, at from pipeline_events "
            "where org_id = %s and run_id = %s order by at, id",
            (ORG_ID, run_id),
        )
        fields = await all_(
            conn,
            "select distinct on (field) field, value, confidence from invoice_fields "
            "where invoice_id = %s and field in ('vendor_name', 'invoice_number', 'invoice_date', "
            "'po_reference', 'subtotal', 'tax', 'total', 'currency') order by field, version desc",
            (run["invoice_id"],),
        )
        match_lines = await all_(
            conn,
            "select il.line_no, il.description, il.qty, il.uom, il.unit_price, "
            "ml.expected_unit_price, ml.expected_source, ml.delta_amount, ml.verdict "
            "from match_results m join match_line_results ml on ml.match_result_id = m.id "
            "join invoice_lines il on il.id = ml.invoice_line_id and il.invoice_id = m.invoice_id "
            "where m.invoice_id = %s order by il.line_no",
            (run["invoice_id"],),
        )
    return ok({"run": run, "events": events, "fields": fields, "match_lines": match_lines})


@router.post("/runs/{run_id}/advance")
async def advance(run_id: UUID):
    if get_settings().invoiceiq_request_driven:
        async with connection() as conn:
            run = await one(conn, RUNS + " and r.id = %s", (ORG_ID, run_id))
        if run is None:
            raise ApiError("NOT_FOUND", "Run not found")
        if run["status"] == "running":
            from app.orchestrator.worker import advance_run

            await advance_run(str(run_id))
    return await detail(run_id)


@router.post("/upload", status_code=201)
async def upload(request: Request, filename: str = "invoice.pdf"):
    blob = await request.body()
    mime, pages = validate_document(blob, filename)
    async with connection() as conn:
        if not await val(conn, "select is_demo from orgs where id = %s", (ORG_ID,)):
            raise ApiError("DB_UNAVAILABLE", "Demo procurement data has not been seeded")
    if await _over_limit("public-demo:uploads", 120, 86400):
        raise ApiError("RATE_LIMITED", "The shared demo has reached its daily upload limit")

    digest = hashlib.sha256(blob).hexdigest()
    path = f"org/{ORG_ID}/uploads/{digest}"
    await upload_object(path, blob, mime)
    body = IngestBody(org_id=ORG_ID, storage_path=path, original_filename=filename)
    return await ingest_document(body, request, Principal("service"), blob, media=(mime, pages), public_demo=True)
