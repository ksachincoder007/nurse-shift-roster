import { spawn } from "node:child_process";

/**
 * Thin Node bridge to the Python optimization engine.
 *
 * Every API route in this app spawns `python3 -m backend.cli <command>` and
 * talks JSON over stdin/stdout. The Python package in /backend is the actual
 * product surface: the Next.js layer only proxies so the engine is reachable
 * from the preview environment.
 */

export class EngineError extends Error {
  status: number;

  constructor(message: string, status = 500) {
    super(message);
    this.name = "EngineError";
    this.status = status;
  }
}

type RunOptions = {
  input?: unknown;
  timeoutMs?: number;
};

const PYTHON_TIMEOUT_MS = 120_000;

export async function runEngine<T = unknown>(
  args: string[],
  options: RunOptions = {},
): Promise<T> {
  const python = process.env.PYTHON_BIN ?? "python3";
  const timeoutMs = options.timeoutMs ?? PYTHON_TIMEOUT_MS;

  return new Promise<T>((resolve, reject) => {
    const child = spawn(python, ["-m", "backend.cli", ...args], {
      cwd: process.cwd(),
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONIOENCODING: "utf-8" },
    });

    let stdout = "";
    let stderr = "";
    let settled = false;

    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        child.kill("SIGKILL");
        reject(new EngineError(`Python engine timed out after ${timeoutMs} ms`, 504));
      }
    }, timeoutMs);

    child.stdout.on("data", (chunk: Buffer) => {
      stdout += chunk.toString("utf8");
    });
    child.stderr.on("data", (chunk: Buffer) => {
      stderr += chunk.toString("utf8");
    });

    child.on("error", (error: Error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(
        new EngineError(
          `Could not start the Python engine (${python}). ${error.message}`,
          503,
        ),
      );
    });

    child.on("close", (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      const raw = stdout.trim();
      if (!raw) {
        reject(
          new EngineError(
            stderr.trim() || `Python engine exited with code ${code ?? "unknown"}`,
            502,
          ),
        );
        return;
      }
      try {
        const parsed = JSON.parse(raw) as unknown;
        if (code !== 0) {
          const message =
            typeof parsed === "object" && parsed !== null && "error" in parsed
              ? String((parsed as { error: unknown }).error)
              : `Python engine exited with code ${code ?? "unknown"}`;
          reject(new EngineError(message, 400));
          return;
        }
        resolve(parsed as T);
      } catch {
        reject(new EngineError(stderr.trim() || "Python engine returned malformed JSON", 502));
      }
    });

    if (options.input === undefined) {
      child.stdin.end();
    } else {
      child.stdin.end(JSON.stringify(options.input));
    }
  });
}

export function engineErrorResponse(error: unknown): Response {
  const status = error instanceof EngineError ? error.status : 500;
  const message = error instanceof Error ? error.message : "Unexpected engine error";
  return Response.json({ error: message, engine: "python" }, { status });
}

export function clampSeed(value: unknown, fallback = 7): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.max(0, Math.min(1_000_000, Math.trunc(parsed)));
}

export type AlgorithmKey =
  | "plain_backtracking"
  | "backtracking_fc_lcv"
  | "hill_climbing"
  | "genetic_algorithm"
  | "simulated_annealing";

export const ALGORITHM_KEYS: AlgorithmKey[] = [
  "plain_backtracking",
  "backtracking_fc_lcv",
  "hill_climbing",
  "genetic_algorithm",
  "simulated_annealing",
];

export function resolveAlgorithm(value: unknown, fallback: AlgorithmKey = "backtracking_fc_lcv"): AlgorithmKey {
  return ALGORITHM_KEYS.includes(value as AlgorithmKey) ? (value as AlgorithmKey) : fallback;
}
