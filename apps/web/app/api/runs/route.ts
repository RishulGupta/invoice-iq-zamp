import { demoRequest } from "@/lib/demo";

export async function GET() {
  return demoRequest("/v1/demo/runs");
}
