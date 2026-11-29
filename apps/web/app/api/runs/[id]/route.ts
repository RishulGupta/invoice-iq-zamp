import { demoRequest } from "@/lib/demo";

export const maxDuration = 60;

type Context = { params: Promise<{ id: string }> };

async function runResponse({ params }: Context, advance: boolean) {
  const { id } = await params;
  if (!/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(id)) {
    return Response.json({ error: "Run not found" }, { status: 404 });
  }
  const path = "/v1/demo/runs/" + id;
  return advance ? demoRequest(path + "/advance", Buffer.alloc(0)) : demoRequest(path);
}

export function GET(_request: Request, context: Context) {
  return runResponse(context, false);
}

export function POST(_request: Request, context: Context) {
  return runResponse(context, true);
}
