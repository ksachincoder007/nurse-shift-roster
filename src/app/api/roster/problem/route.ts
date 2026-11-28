import { engineErrorResponse, runEngine } from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const payload = await runEngine<Record<string, unknown>>(["problem"], { timeoutMs: 30_000 });
    return Response.json(payload);
  } catch (error) {
    return engineErrorResponse(error);
  }
}
