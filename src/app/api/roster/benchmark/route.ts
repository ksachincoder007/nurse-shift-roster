import { ALGORITHM_KEYS, clampSeed, engineErrorResponse, runEngine } from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 120;

type BenchmarkBody = {
  algorithms?: unknown;
  seed?: unknown;
  constraints?: Record<string, unknown> | null;
};

export async function POST(request: Request) {
  try {
    let body: BenchmarkBody = {};
    try {
      body = (await request.json()) as BenchmarkBody;
    } catch {
      body = {};
    }
    const requested = Array.isArray(body.algorithms)
      ? body.algorithms.filter(
          (key): key is string => typeof key === "string" && (ALGORITHM_KEYS as string[]).includes(key),
        )
      : [];
    const algorithms = requested.length > 0 ? requested : ALGORITHM_KEYS;
    const seed = clampSeed(body.seed);
    const constraints =
      body.constraints && typeof body.constraints === "object" ? body.constraints : undefined;

    const payload = await runEngine<Record<string, unknown>>(
      ["benchmark", "--input", "-", "--seed", String(seed)],
      {
        input: { algorithms, seed, constraints },
        timeoutMs: 120_000,
      },
    );
    return Response.json(payload);
  } catch (error) {
    return engineErrorResponse(error);
  }
}
