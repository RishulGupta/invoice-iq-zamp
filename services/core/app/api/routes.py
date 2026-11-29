"""/v1 endpoints: ingest, runs, copilot, exception drafts (contracts/core-api.md)."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db.pool import connection
from app.domain.erp_export import invoice_to_netsuite_bill, invoice_to_quickbooks_bill, invoices_to_csv
from app.repo import exceptions as exc_repo
from app.repo import invoices as inv_repo
from app.repo import journal, master
from app.repo import runs as runs_repo
from app.repo.sql import all_, exists_fn, one, val

from .auth import Principal, byok, client_ip, require_role, user_only, user_or_service
from .envelope import ApiError, as_json, ok

log = logging.getLogger("invoice_uploader.api")
router = APIRouter(prefix="/v1")

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
UPLOADS_PER_DAY = 50  # per client IP
UPLOADS_PER_USER_PER_DAY = 100  # per user: forwarded IPs can be spoofed when core is called directly
REGENERATES_PER_HOUR = 20  # per user; each regenerate is a live resolution-agent run
BYOK_TTL_S = 900


# ------------------------------------------------------------------------------------------- ingest


class IngestBody(BaseModel):
    org_id: str
    channel: Literal["upload", "photo", "email", "portal", "edi"] = "upload"
    storage_path: str
    original_filename: str | None = None
    source_meta: dict[str, Any] = Field(default_factory=dict)
    extraction_mode: Literal["live", "recorded", "simulated"] | None = None


class IngestBatchItem(BaseModel):
    channel: Literal["upload", "photo", "email", "portal", "edi"] = "upload"
    storage_path: str
    original_filename: str | None = None
    source_meta: dict[str, Any] = Field(default_factory=dict)


class IngestBatchBody(BaseModel):
    org_id: str
    items: list[IngestBatchItem] = Field(min_length=1, max_length=10)


def sniff_mime(blob: bytes, name: str | None) -> str:
    if blob[:5] == b"%PDF-":
        return "application/pdf"
    if blob[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp"
    raise ApiError(
        "INVALID", f"Unsupported file type{f' ({name})' if name else ''}: upload a PDF, JPEG or PNG"
    )


def pdf_pages(blob: bytes) -> int:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(blob)
    except Exception as e:
        raise ApiError("INVALID", "The PDF could not be read") from e
    try:
        return len(pdf)
    finally:
        pdf.close()


def phash_of(blob: bytes, mime: str) -> str | None:
    try:
        from app.demo.corpus.photo import phash_hex

        return phash_hex(blob, mime)
    except Exception:
        try:
            import imagehash
            from PIL import Image

            if mime.startswith("image/"):
                return str(imagehash.phash(Image.open(io.BytesIO(blob))))
        except Exception:
            return None
    return None


def _remember_key(request: Request, run_id: str, key: str) -> None:
    keys: dict[str, str] = request.app.state.byok_keys
    keys[run_id] = key
    asyncio.get_running_loop().call_later(BYOK_TTL_S, keys.pop, run_id, None)


async def _over_limit(key: str, limit: int, window_seconds: int) -> bool:
    """Fixed-window limit via `rate_limit_hit` on the service connection (true when over)."""
    async with connection() as conn:
        return bool(
            await exists_fn(conn, "rate_limit_hit")
            and await val(
                conn, "select public.rate_limit_hit(%s, %s, %s) as over", (key, limit, window_seconds)
            )
        )


@router.post("/documents/ingest", status_code=201)
async def ingest(body: IngestBody, request: Request, p: Principal = Depends(user_or_service)) -> Any:
    await require_role(p, body.org_id, "ap_clerk")
    prefix = f"org/{body.org_id}/"
    if not body.storage_path.startswith(prefix) or ".." in body.storage_path:
        raise ApiError("INVALID", "storage_path must be under the organization's prefix")
    if not p.is_service and (
        await _over_limit(f"upload:ip:{client_ip(request)}", UPLOADS_PER_DAY, 86400)
        or await _over_limit(f"upload:user:{p.user_id}", UPLOADS_PER_USER_PER_DAY, 86400)
    ):
        raise ApiError("RATE_LIMITED", "Upload limit reached for today")
    from app.repo.storage import download_object

    try:
        blob = await download_object(body.storage_path, max_bytes=MAX_BYTES)
    except FileNotFoundError as e:
        raise ApiError("NOT_FOUND", "Uploaded file not found in storage") from e
    except ValueError as e:
        raise ApiError("INVALID", "File is larger than 10 MB") from e
    return await ingest_document(body, request, p, blob)


def validate_document(blob: bytes, filename: str | None) -> tuple[str, int]:
    if len(blob) > MAX_BYTES:
        raise ApiError("INVALID", "File is larger than 10 MB")
    mime = sniff_mime(blob, filename)
    pages = pdf_pages(blob) if mime == "application/pdf" else 1
    if pages > MAX_PAGES:
        raise ApiError("INVALID", f"Documents are limited to {MAX_PAGES} pages")
    return mime, pages


async def ingest_document(
    body: IngestBody,
    request: Request,
    p: Principal,
    blob: bytes,
    *,
    media: tuple[str, int] | None = None,
    public_demo: bool = False,
) -> Any:
    mime, pages = media or validate_document(blob, body.original_filename)
    sha = hashlib.sha256(blob).hexdigest()
    phash = await asyncio.to_thread(phash_of, blob, mime)
    mode = body.extraction_mode or (
        "live" if not p.is_service else body.source_meta.get("extraction_mode", "live")
    )
    if mode != "live":
        if not request.app.state.settings.allow_fixture_extraction:
            raise ApiError("INVALID", "Fixture-based extraction is disabled in this environment")
        mode = "live"  # uploads always run live extraction
    meta = {**body.source_meta, "extraction_mode": mode}
    meta.pop("public_demo", None)
    if public_demo:
        meta["public_demo"] = True
    if p.user_id:
        meta.setdefault("uploaded_by", p.user_id)
    now = datetime.now(UTC)
    async with connection() as conn, conn.transaction():
        # Serialize identical submissions while retaining the database uniqueness constraint.
        await conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{body.org_id}:{sha}",))
        existing = await runs_repo.find_document_by_sha(conn, body.org_id, sha)
        if existing is not None:
            run = await runs_repo.latest_run_for_document(conn, str(existing["id"]))
            if run is not None:
                await journal.emit_event(
                    conn,
                    org_id=body.org_id,
                    run_id=str(run["id"]),
                    stage="intake",
                    status="skipped",
                    at=now,
                    summary="Re-delivery ignored — same SHA-256",
                    sub=f"{body.channel} · {body.original_filename or body.storage_path}",
                    detail={"redelivered": True, "storage_path": body.storage_path, "actor_id": p.user_id},
                )
            await journal.write_audit(
                conn,
                org_id=body.org_id,
                actor_type="user" if p.user_id else "system",
                actor_id=p.user_id,
                action="document.redelivered",
                entity_type="document",
                entity_id=str(existing["id"]),
                after={"sha256": sha, "storage_path": body.storage_path},
            )
            # The public demo can reopen a prior demo run, without exposing operator uploads.
            demo_run = (
                run if public_demo and (existing.get("source_meta") or {}).get("public_demo") is True
                else None
            )
            return ok(
                {
                    "document_id": str(existing["id"]),
                    "run_id": str(demo_run["id"]) if demo_run else None,
                    "run_number": int(demo_run["run_number"]) if demo_run else None,
                    "redelivered": True,
                },
                201,
            )
        doc = await runs_repo.insert_document(
            conn,
            org_id=body.org_id,
            channel=body.channel,
            storage_path=body.storage_path,
            sha256=sha,
            mime=mime,
            received_at=now,
            page_count=pages,
            phash=phash,
            original_filename=body.original_filename,
            source_meta=meta,
        )
        assert doc is not None
        run = await runs_repo.create_run(
            conn,
            org_id=body.org_id,
            document_id=str(doc["id"]),
            started_at=now,
            context={"extraction_mode": mode},
            workflow_version=request.app.state.settings.orchestrator_version,
        )
    if (k := byok(request)) is not None:
        _remember_key(request, str(run["id"]), k)
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.wake()
    return ok(
        {
            "document_id": str(doc["id"]),
            "run_id": str(run["id"]),
            "run_number": int(run["run_number"]),
            "redelivered": False,
        },
        201,
    )


@router.post("/documents/ingest-batch", status_code=201)
async def ingest_batch(body: IngestBatchBody, request: Request, p: Principal = Depends(user_or_service)) -> Any:
    """Ingest up to 10 uploaded files in one request, returning per-file run IDs or validation errors."""
    results: list[dict[str, Any]] = []
    for item in body.items:
        single = IngestBody(
            org_id=body.org_id,
            channel=item.channel,
            storage_path=item.storage_path,
            original_filename=item.original_filename,
            source_meta=item.source_meta,
        )
        try:
            resp = await ingest(single, request, p)
            payload = resp.body if hasattr(resp, "body") else None
            if payload is not None:
                import json as _json

                parsed = _json.loads(payload)
                results.append(
                    {
                        "storage_path": item.storage_path,
                        "original_filename": item.original_filename,
                        "ok": True,
                        **parsed.get("data", {}),
                    }
                )
        except ApiError as exc:
            results.append(
                {
                    "storage_path": item.storage_path,
                    "original_filename": item.original_filename,
                    "ok": False,
                    "error": {"code": exc.code, "message": exc.message},
                }
            )
    return ok({"items": results}, 201)


async def _run_status_rows(run_ids: str, p: Principal) -> list[dict[str, Any]]:
    """Batch poll run progress + live extraction summary for uploaded files."""
    raw_ids = [r.strip() for r in run_ids.split(",") if r.strip()][:25]
    if not raw_ids:
        return []
    out: list[dict[str, Any]] = []
    async with connection() as conn:
        for rid in raw_ids:
            try:
                run = await runs_repo.get_run(conn, rid)
            except Exception:
                continue
            if run is None:
                continue
            await require_role(p, str(run["org_id"]), "viewer")
            events = await runs_repo.run_events(conn, rid)
            ext_event = next((e for e in reversed(events) if e.get("stage") == "extraction"), None)
            inv_row: dict[str, Any] | None = None
            if run.get("invoice_id"):
                cur = await conn.execute(
                    "select i.id::text as invoice_id, i.invoice_number, i.total, i.currency::text as currency,"
                    " i.doc_confidence, i.gate_passed, i.status, i.extraction_mode,"
                    " i.vendor_tax_id, i.customer_name, i.discount,"
                    " (select f.value from public.invoice_fields f where f.invoice_id = i.id and f.field = 'vendor_name' order by f.version desc limit 1) as extracted_vendor,"
                    " v.display_name as matched_vendor,"
                    " (select count(*) from public.invoice_lines l where l.invoice_id = i.id) as line_count "
                    "from public.invoices i left join public.vendors v on v.id = i.vendor_id "
                    "where i.id = %s",
                    (run["invoice_id"],),
                )
                inv_row = await cur.fetchone()
            row = {k: run.get(k) for k in RUN_FIELDS}
            if inv_row is not None:
                row["invoice"] = inv_row
            if ext_event is not None:
                row["extraction_detail"] = ext_event.get("detail") or {}
            row["last_event_summary"] = events[-1].get("summary") if events else None
            out.append(row)
    return out


@router.get("/runs/status")
async def runs_status(run_ids: str, p: Principal = Depends(user_or_service)) -> Any:
    return ok({"runs": as_json(await _run_status_rows(run_ids, p))})


@router.post("/runs/status")
async def advance_status(run_ids: str, p: Principal = Depends(user_or_service)) -> Any:
    rows = await _run_status_rows(run_ids, p)
    if get_settings().invoiceiq_request_driven:
        from app.orchestrator.worker import advance_run

        for run in rows:
            if run["status"] == "running" and await advance_run(str(run["id"])):
                rows = await _run_status_rows(run_ids, p)
                break
    return ok({"runs": as_json(rows)})


# ------------------------------------------------------------------------------------------- runs


async def _run_for(p: Principal, run_id: str) -> dict[str, Any]:
    async with connection() as conn:
        try:
            run = await runs_repo.get_run(conn, run_id)
        except Exception as e:
            raise ApiError("NOT_FOUND", "Run not found") from e
    if run is None:
        raise ApiError("NOT_FOUND", "Run not found")
    await require_role(p, str(run["org_id"]), "viewer")
    return run


RUN_FIELDS = (
    "id",
    "run_number",
    "org_id",
    "document_id",
    "invoice_id",
    "status",
    "current_stage",
    "next_stage",
    "attempt",
    "next_attempt_at",
    "wait_exception_id",
    "last_error",
    "workflow_version",
    "started_at",
    "finished_at",
)


@router.post("/runs/{run_id}/wake", status_code=202)
async def wake(run_id: str, request: Request, p: Principal = Depends(user_or_service)) -> Any:
    run = await _run_for(p, run_id)
    async with connection() as conn:
        await runs_repo.notify_run(conn, run_id)
    worker = getattr(request.app.state, "worker", None)
    if worker is not None:
        worker.wake()
    elif get_settings().invoiceiq_request_driven and run["status"] == "running":
        from app.orchestrator.worker import advance_run

        await advance_run(run_id)
    return ok({"run_id": run_id, "status": run["status"], "queued": run["status"] == "running"}, 202)


@router.get("/runs/{run_id}")
async def get_run(run_id: str, p: Principal = Depends(user_or_service)) -> Any:
    run = await _run_for(p, run_id)
    async with connection() as conn:
        events = await runs_repo.run_events(conn, run_id)
    return ok({"run": as_json({k: run.get(k) for k in RUN_FIELDS}), "events": as_json(events)})


# ------------------------------------------------------------------------------------------- copilot


class AskBody(BaseModel):
    org_id: str
    question: str = Field(min_length=1, max_length=500)
    context: dict[str, Any] | None = None
    stream: bool = False


@router.post("/copilot/ask")
async def copilot_ask(body: AskBody, request: Request, p: Principal = Depends(user_only)) -> Any:
    await require_role(p, body.org_id, "viewer")
    if not p.is_service:
        async with connection() as conn:
            if await exists_fn(conn, "rate_limit_hit") and await val(
                conn,
                "select public.rate_limit_hit(%s, %s, %s) as over",
                (f"copilot:user:{p.user_id}", 60, 3600),
            ):
                raise ApiError("RATE_LIMITED", "Too many questions — try again in a while")
    from app.ai import ask, sse, stream_ask

    key = byok(request)
    wants_sse = body.stream or "text/event-stream" in (request.headers.get("accept") or "")
    if wants_sse:

        async def gen():  # type: ignore[no-untyped-def]
            try:
                async for ev in stream_ask(body.org_id, body.question, body.context, key):
                    yield sse(ev)
            except Exception as e:
                log.warning("copilot stream failed: %s", type(e).__name__)
                yield sse(
                    {
                        "event": "error",
                        "data": {"code": "INTERNAL", "message": "Copilot failed", "retryable": True},
                    }
                )

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    ans = await ask(body.org_id, body.question, body.context, key)
    return ok(as_json(ans.to_dict()))


# ------------------------------------------------------------------------------------------- drafts


class DraftBody(BaseModel):
    kind: Literal["vendor_notice", "explanation"] = "vendor_notice"
    regenerate: bool = False


@router.post("/exceptions/{exception_id}/draft")
async def exception_draft(
    exception_id: str, body: DraftBody, request: Request, p: Principal = Depends(user_or_service)
) -> Any:
    async with connection() as conn:
        try:
            org = await val(conn, "select org_id::text from exceptions where id = %s", (exception_id,))
        except Exception:
            org = None
    if org is None:
        raise ApiError("NOT_FOUND", "Exception not found")
    await require_role(p, org, "ap_clerk")
    if body.regenerate and not p.is_service and await _over_limit(
        f"draft:user:{p.user_id}", REGENERATES_PER_HOUR, 3600
    ):
        raise ApiError("RATE_LIMITED", "Too many regenerated drafts this hour; try again later")
    from app.ai import draft_for_exception

    d = await draft_for_exception(exception_id, byok(request), kind=body.kind, regenerate=body.regenerate)
    return ok(as_json(d.to_dict()))


# ------------------------------------------------------------------------------------------- task decompression & export


@router.get("/invoices/{invoice_id}/decompression")
async def invoice_decompression(invoice_id: str, p: Principal = Depends(user_or_service)) -> Any:
    """Task Decompression: Returns the complete, auditable 7-step investigation trail for this invoice."""
    async with connection() as conn:
        inv = await inv_repo.get_invoice(conn, invoice_id)
        if inv is None:
            raise ApiError("NOT_FOUND", "Invoice not found")
        await require_role(p, str(inv["org_id"]), "viewer")

        fields = await inv_repo.latest_fields(conn, invoice_id)
        lines = await inv_repo.lines(conn, invoice_id)
        mr = await inv_repo.match_result(conn, invoice_id)
        fraud_signals = await inv_repo.fraud_signals(conn, invoice_id)
        excs = await exc_repo.invoice_exceptions(conn, invoice_id)
        vendor = await master.get_vendor(conn, str(inv["vendor_id"])) if inv.get("vendor_id") else None
        clause_citations = await all_(
            conn,
            "select distinct cp.clause_ref as clause, c.title as subject "
            "from match_line_results ml join match_results m on m.id = ml.match_result_id "
            "join contract_prices cp on cp.id = ml.contract_price_id "
            "join contracts c on c.id = cp.contract_id where m.invoice_id = %s and cp.clause_ref is not null "
            "order by clause, subject",
            (invoice_id,),
        )

        # Step 1: Intake & SHA-256 Integrity
        step_1_intake = {
            "name": "1. Multi-Channel Intake & SHA-256 Digest",
            "status": "passed",
            "timestamp": inv.get("received_at"),
            "evidence": {
                "channel": inv.get("channel"),
                "sha256": inv.get("sha256"),
                "source_meta": inv.get("source_meta"),
            },
        }

        # Step 2: Extraction & Confidence Gate
        doc_conf = float(inv.get("doc_confidence") or 0.0)
        gate_passed = inv.get("gate_passed", False)
        step_2_extraction = {
            "name": "2. Hybrid Extraction & Decimal Confidence Gate",
            "status": "passed" if gate_passed else "review_required",
            "evidence": {
                "doc_confidence": doc_conf,
                "confidence_gate": 0.90,
                "field_floor": 0.75,
                "gate_passed": gate_passed,
                "extracted_fields": {k: v.get("value") for k, v in fields.items()},
                "lines_count": len(lines),
                "extraction_mode": inv.get("extraction_mode"),
            },
        }

        # Step 3: Vendor Identity & Tax Validation
        tax_id = inv.get("vendor_tax_id") or (fields.get("vendor_tax_id") or {}).get("value")
        step_3_vendor = {
            "name": "3. Vendor Identity & Master Record Cross-Check",
            "status": "passed" if vendor else "unrecognized",
            "evidence": {
                "vendor_id": inv.get("vendor_id"),
                "vendor_name": vendor.get("display_name") if vendor else None,
                "vendor_tax_id": tax_id,
                "w9_on_file": bool(vendor.get("w9_bank_fingerprint")) if vendor else False,
                "remit_address": vendor.get("remit_address") if vendor else None,
            },
        }

        # Step 4: Procurement Alignment (3-Way Match & Tolerances)
        match_clean = bool(mr and mr.get("verdict") == "clean")
        step_4_match = {
            "name": "4. 3-Way Match & Decimal Tolerance Verification",
            "status": "passed" if match_clean else "variance_flagged",
            "evidence": {
                "po_number": inv.get("po_number"),
                "verdict": mr.get("verdict") if mr else "no_match_run",
                "lines_verified": mr.get("lines_verified") if mr else 0,
                "lines_total": mr.get("lines_total") if mr else len(lines),
                "total_delta": mr["total_delta"] if mr else None,
                "tolerance_pct": mr["tolerance_pct"] if mr else None,
                "tolerance_abs": mr["tolerance_abs"] if mr else None,
            },
        }

        # Step 5: Contract Pricing & Terms Catalog
        step_5_contract = {
            "name": "5. Active Contract Clause & Terms Verification",
            "status": "referenced" if clause_citations else "not_referenced",
            "evidence": {
                "clause_citations": clause_citations,
            },
        }

        # Step 6: Risk & Anomaly Screening
        fraud_hold = any(exc["type"] == "new_vendor_screen" for exc in excs)
        step_6_screening = {
            "name": "6. Anomaly, Duplicate & Bank Details Screening",
            "status": "flagged" if fraud_hold else "clear",
            "evidence": {
                "fraud_signals": fraud_signals,
                "fraud_score": min(Decimal(1), sum((s["weight"] for s in fraud_signals), Decimal(0))),
                "bank_hold": fraud_hold,
            },
        }

        # Step 7: Grounded Resolution & Recommendation
        rec = await one(
            conn,
            "select r.action, r.pay_amount, r.hold_amount, r.reasons from recommendations r "
            "join exceptions e on e.id = r.exception_id where e.invoice_id = %s "
            "order by e.opened_at desc, e.id desc limit 1",
            (invoice_id,),
        )
        step_7_recommendation = {
            "name": "7. Grounded Decision Recommendation & Evidence Rationale",
            "status": "resolved" if inv.get("status") in ("approved", "posted") else "awaiting_human_decision",
            "evidence": {
                "recommended_action": rec.get("action") if rec else "approve_as_is" if match_clean else "review",
                "pay_amount": rec["pay_amount"] if rec else inv["total"] if inv["status"] in ("approved", "posted") else None,
                "hold_amount": rec["hold_amount"] if rec else None,
                "reasons": rec.get("reasons") if rec else [],
                "current_status": inv.get("status"),
            },
        }

        trail = [
            step_1_intake,
            step_2_extraction,
            step_3_vendor,
            step_4_match,
            step_5_contract,
            step_6_screening,
            step_7_recommendation,
        ]

    return ok({"invoice_id": invoice_id, "task_decompression_trail": as_json(trail)})


@router.get("/invoices/{invoice_id}/export")
async def invoice_export(
    invoice_id: str,
    format: Literal["quickbooks", "netsuite", "csv"] = "quickbooks",
    p: Principal = Depends(user_or_service),
) -> Any:
    """Generate canonical ERP bill export payload (QuickBooks Bill, NetSuite VendorBill, or CSV)."""
    async with connection() as conn:
        inv = await inv_repo.get_invoice(conn, invoice_id)
        if inv is None:
            raise ApiError("NOT_FOUND", "Invoice not found")
        await require_role(p, str(inv["org_id"]), "viewer")

        lines = await inv_repo.lines(conn, invoice_id)
        vendor = await master.get_vendor(conn, str(inv["vendor_id"])) if inv.get("vendor_id") else None

        if format == "csv":
            csv_data = invoices_to_csv([
                {
                    "id": inv["id"],
                    "invoice_number": inv.get("invoice_number"),
                    "vendor_name": (vendor or {}).get("display_name") or inv.get("extracted_vendor"),
                    "vendor_tax_id": inv.get("vendor_tax_id"),
                    "invoice_date": inv.get("invoice_date"),
                    "total": inv.get("total"),
                    "currency": inv.get("currency"),
                    "approved_amount": inv.get("total"),
                    "hold_amount": 0.0,
                    "status": inv.get("status"),
                    "erp_ref": inv.get("erp_ref"),
                    "line_count": len(lines),
                    "doc_confidence": inv.get("doc_confidence"),
                    "sha256": inv.get("sha256"),
                }
            ])
            return PlainTextResponse(csv_data, media_type="text/csv")

        if format == "netsuite":
            payload = invoice_to_netsuite_bill(inv, lines, vendor)
            return ok(as_json(payload))

        payload = invoice_to_quickbooks_bill(inv, lines, vendor)
        return ok(as_json(payload))


@router.get("/invoices/export-batch")
async def invoices_export_batch(
    org_id: str,
    status: str | None = None,
    p: Principal = Depends(user_or_service),
) -> Any:
    """Export all approved and posted invoices for ERP batch integration as CSV."""
    await require_role(p, org_id, "viewer")
    async with connection() as conn:
        cur = await conn.execute(
            "select i.id::text as id, i.invoice_number, v.display_name as vendor_name, "
            " i.vendor_tax_id, i.invoice_date, i.total, i.currency::text as currency, "
            " i.status, i.erp_ref, i.doc_confidence, i.sha256, "
            " (select count(*) from public.invoice_lines l where l.invoice_id = i.id) as line_count "
            "from public.invoices i left join public.vendors v on v.id = i.vendor_id "
            "where i.org_id = %s and (%s::text is null or i.status = %s::public.invoice_status) "
            "order by i.received_at desc limit 100",
            (org_id, status, status),
        )
        rows = await cur.fetchall()
        csv_data = invoices_to_csv(rows)
        return PlainTextResponse(csv_data, media_type="text/csv")
