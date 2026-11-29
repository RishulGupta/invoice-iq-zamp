import { NextResponse, type NextRequest } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { jsonError, UUID } from "@/lib/auth/capture";
import { coreUrl } from "@/lib/core";

export const dynamic = "force-dynamic";
export const maxDuration = 60;

/**
 * GET /api/capture/status?runIds=<uuid>,<uuid>
 * Proxies live pipeline + extraction status for uploaded documents to core /v1/runs/status.
 */
export async function GET(request: NextRequest) {
  const raw = request.nextUrl.searchParams.get("runIds") ?? "";
  const ids = raw
    .split(",")
    .map((s) => s.trim())
    .filter((s) => UUID.test(s))
    .slice(0, 25);
  if (ids.length === 0) {
    return NextResponse.json({ ok: true, data: { runs: [] } });
  }

  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) {
    return jsonError(401, "FORBIDDEN", "Sign in required.");
  }

  const base = coreUrl();
  if (!base) {
    return jsonError(503, "UNAVAILABLE", "Core service not configured.", true);
  }

  let res: Response;
  const requestDriven = Boolean(process.env.INVOICEIQ_CORE_URL);
  try {
    res = await fetch(`${base}/v1/runs/status?run_ids=${encodeURIComponent(ids.join(","))}`, {
      method: requestDriven ? "POST" : "GET",
      headers: { authorization: `Bearer ${session.access_token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(requestDriven ? 54_000 : 10_000),
    });
  } catch {
    return jsonError(503, "UNAVAILABLE", "Core service unreachable.", true);
  }

  const body = await res.json().catch(() => null);
  if (!res.ok || !body?.ok) {
    return jsonError(res.status || 502, body?.error?.code ?? "INTERNAL", body?.error?.message ?? "Could not fetch run status.");
  }
  return NextResponse.json({ ok: true, data: body.data });
}
