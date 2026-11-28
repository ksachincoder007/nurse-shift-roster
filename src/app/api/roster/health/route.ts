import { engineErrorResponse, runEngine } from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const payload = await runEngine<Record<string, unknown>>(["health"], { timeoutMs: 20_000 });
    return Response.json({ ...payload, bridge: "nextjs->python" });
  } catch (error) {
    return engineErrorResponse(error);
  }
}
