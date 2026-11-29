import "server-only";
import { createHmac } from "node:crypto";
import { coreUrl } from "@/lib/core";

export async function demoRequest(path: string, body?: Buffer, filename?: string): Promise<Response> {
  if (process.env.ENABLE_PUBLIC_DEMO !== "true") {
    return Response.json({ error: "The demo is disabled." }, { status: 503 });
  }
  const base = coreUrl();
  const secret = process.env.CORE_HMAC_SECRET;
  if (!base || !secret) return Response.json({ error: "The invoice pipeline is not configured." }, { status: 503 });

  const method = body ? "POST" : "GET";
  const timestamp = Math.floor(Date.now() / 1000);
  const mac = createHmac("sha256", secret).update(`${timestamp}.${method}.${path}.`);
  if (body) mac.update(body);
  const url = new URL(`${base}${path}`);
  if (filename) url.searchParams.set("filename", filename);

  try {
    const response = await fetch(url, {
      method,
      headers: {
        "x-invoice-signature": `t=${timestamp},v2=${mac.digest("hex")}`,
        ...(body && { "content-type": "application/octet-stream" }),
      },
      body: body ? new Uint8Array(body) : undefined,
      signal: AbortSignal.timeout(path.endsWith("/advance") ? 54_000 : 30_000),
      cache: "no-store",
    });
    const payload = await response.json();
    if (response.ok && payload.ok) {
      return Response.json(payload.data, { status: response.status, headers: { "cache-control": "no-store" } });
    }
    const message = response.status >= 500 && payload.error?.code !== "DB_UNAVAILABLE"
      ? "The invoice pipeline could not complete the request."
      : payload.error?.message ?? "The invoice pipeline rejected the request.";
    return Response.json({ error: message }, { status: response.ok ? 502 : response.status });
  } catch {
    return Response.json({ error: "The invoice pipeline is unreachable." }, { status: 503 });
  }
}
