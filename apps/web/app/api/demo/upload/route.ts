import { demoRequest } from "@/lib/demo";

const MAX_BYTES = 4 * 1024 * 1024;

export async function POST(request: Request) {
  if (request.headers.get("content-type") !== "application/octet-stream") {
    return Response.json({ error: "Expected an invoice file." }, { status: 415 });
  }
  const reader = request.body?.getReader();
  if (!reader) return Response.json({ error: "Choose a file first." }, { status: 400 });

  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BYTES) {
      await reader.cancel();
      return Response.json({ error: "File must be 4 MB or smaller." }, { status: 413 });
    }
    chunks.push(value);
  }
  if (!size) return Response.json({ error: "The selected file is empty." }, { status: 422 });

  const filename = new URL(request.url).searchParams.get("filename")?.slice(0, 200);
  return demoRequest("/v1/demo/upload", Buffer.concat(chunks, size), filename);
}
