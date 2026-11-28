import { engineErrorResponse, runEngine } from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ProblemPayload = {
  algorithms: unknown;
  constraints: unknown;
  transitions: unknown;
  instance: unknown;
  config: unknown;
  wards: unknown;
  stats: unknown;
};

export async function GET() {
  try {
    const problem = await runEngine<ProblemPayload>(["problem"], { timeoutMs: 30_000 });
    return Response.json({
      algorithms: problem.algorithms,
      constraints: problem.constraints,
      transitions: problem.transitions,
      instance: problem.instance,
      config: problem.config,
      wards: problem.wards,
      stats: problem.stats,
      source: "backend/engine.py",
    });
  } catch (error) {
    return engineErrorResponse(error);
  }
}
