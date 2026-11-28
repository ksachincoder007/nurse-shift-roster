import {
  clampSeed,
  engineErrorResponse,
  resolveAlgorithm,
  runEngine,
} from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 120;

type SolveBody = {
  algorithm?: unknown;
  seed?: unknown;
  constraints?: Record<string, unknown> | null;
  timeLimitMs?: unknown;
};

export async function POST(request: Request) {
  try {
    let body: SolveBody = {};
    try {
      body = (await request.json()) as SolveBody;
    } catch {
      body = {};
    }
    const algorithm = resolveAlgorithm(body.algorithm);
    const seed = clampSeed(body.seed);
    const constraints =
      body.constraints && typeof body.constraints === "object" ? body.constraints : undefined;

    const payload = await runEngine<Record<string, unknown>>(
      ["solve", "--input", "-", "--algorithm", algorithm, "--seed", String(seed)],
      {
        input: {
          algorithm,
          seed,
          constraints,
          timeLimitMs: body.timeLimitMs,
        },
        timeoutMs: 120_000,
      },
    );
    return Response.json(payload);
  } catch (error) {
    return engineErrorResponse(error);
  }
}
