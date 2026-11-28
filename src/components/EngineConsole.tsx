"use client";

import { useCallback, useEffect, useState } from "react";

type AlgorithmMeta = {
  key: string;
  label: string;
  family: string;
  completeness: string;
  description: string;
  strengths: string[];
  weaknesses: string[];
  seedStrategy: string;
  metaheuristic: boolean;
};

type Fairness = {
  score: number;
  band: string;
  components: Record<string, number>;
  spread: Record<string, number>;
  ideal: Record<string, number>;
  nightDistribution: Record<string, number>;
};

type ComparisonRow = {
  algorithm: string;
  label: string;
  family: string;
  status: string;
  hardSatisfactionPct: number;
  hardViolations: number;
  fairnessScore: number;
  runtimeMs: number;
  evaluations: number | null;
  nodes: number | null;
};

type BenchmarkResponse = {
  comparison: ComparisonRow[];
  summary: {
    feasibleAlgorithms: number;
    totalAlgorithms: number;
    bestAlgorithm: string | null;
    bestFairness: number;
    validAlgorithms: string[];
  };
  meta: { seed: number; days: number; cycleStart: string; warmStart?: { runtimeMs: number; valid: boolean } };
  results: Array<{ algorithm: string; notes: string[] }>;
  winner: {
    algorithm: string;
    label: string;
    runtimeMs: number;
    report: {
      valid: boolean;
      hardViolations: number;
      violationCounts: Record<string, number>;
      fairness: Fairness;
      filledPosts: number;
      requiredPosts: number;
    };
  } | null;
};

type SolveResponse = {
  meta: { algorithm: string; algorithmLabel: string; status: string; runtimeMs: number; stats: Record<string, unknown>; notes: string[] };
  solution: {
    valid: boolean;
    hardViolations: number;
    violationCounts: Record<string, number>;
    fairness: Fairness;
    filledPosts: number;
    requiredPosts: number;
  };
};

const numberFormat = new Intl.NumberFormat("en-US");

function fairnessTone(score: number): string {
  if (score >= 75) return "text-emerald-300";
  if (score >= 65) return "text-cyan-300";
  if (score >= 50) return "text-amber-300";
  return "text-rose-300";
}

function Bar({ value, tone = "bg-cyan-400" }: { value: number; tone?: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
      <div className={`h-full rounded-full ${tone}`} style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
    </div>
  );
}

export default function EngineConsole() {
  const [algorithms, setAlgorithms] = useState<AlgorithmMeta[]>([]);
  const [seed, setSeed] = useState(7);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkResponse | null>(null);
  const [solve, setSolve] = useState<SolveResponse | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/roster/algorithms")
      .then((response) => response.json())
      .then((payload) => {
        if (!cancelled && Array.isArray(payload.algorithms)) {
          setAlgorithms(payload.algorithms as AlgorithmMeta[]);
        }
      })
      .catch(() => {
        /* metadata is non-critical */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const runBenchmark = useCallback(async () => {
    setBusy("benchmark");
    setError(null);
    const started = performance.now();
    try {
      const response = await fetch("/api/roster/benchmark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seed }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? "Benchmark failed");
      setBenchmark(payload as BenchmarkResponse);
      setSolve(null);
      setElapsed(Math.round(performance.now() - started));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Benchmark failed");
    } finally {
      setBusy(null);
    }
  }, [seed]);

  const runSingle = useCallback(async (algorithm: string) => {
    setBusy(algorithm);
    setError(null);
    const started = performance.now();
    try {
      const response = await fetch("/api/roster/solve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ algorithm, seed }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? "Solve failed");
      setSolve(payload as SolveResponse);
      setBenchmark(null);
      setElapsed(Math.round(performance.now() - started));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Solve failed");
    } finally {
      setBusy(null);
    }
  }, [seed]);

  const rows = benchmark?.comparison ?? [];
  const winner = benchmark?.winner ?? null;
  const fairness = solve?.solution.fairness ?? winner?.report.fairness ?? null;
  const violationCounts =
    solve?.solution.violationCounts ?? winner?.report.violationCounts ?? {};

  return (
    <section id="console" className="rounded-2xl border border-white/10 bg-slate-950/60 p-5 shadow-2xl shadow-cyan-950/30 backdrop-blur">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/10 pb-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">live engine console</p>
          <h2 className="mt-1 text-xl font-semibold text-white">Run the Python solvers</h2>
          <p className="mt-1 max-w-xl text-sm text-slate-400">
            Requests hit Next.js routes which spawn <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[12px] text-cyan-200">python3 -m backend.cli</code>.
            Nothing is mocked: the 14-day CSP is solved on each call.
          </p>
        </div>
        <div className="flex items-end gap-2">
          <label className="text-xs text-slate-400">
            <span className="mb-1 block font-mono uppercase tracking-wider">seed</span>
            <input
              type="number"
              min={0}
              value={seed}
              onChange={(event) => setSeed(Number(event.target.value) || 0)}
              className="w-24 rounded-lg border border-white/15 bg-slate-900 px-3 py-2 font-mono text-sm text-white outline-none focus:border-cyan-400"
            />
          </label>
          <button
            type="button"
            onClick={runBenchmark}
            disabled={busy !== null}
            className="rounded-lg bg-cyan-400 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy === "benchmark" ? "Benchmarking…" : "Benchmark all 5"}
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {(algorithms.length > 0
          ? algorithms
          : [
              { key: "plain_backtracking", label: "Plain Backtracking" },
              { key: "backtracking_fc_lcv", label: "Backtracking + FC/LCV" },
              { key: "hill_climbing", label: "Hill Climbing" },
              { key: "genetic_algorithm", label: "Genetic Algorithm" },
              { key: "simulated_annealing", label: "Simulated Annealing" },
            ]
        ).map((algorithm) => (
          <button
            key={algorithm.key}
            type="button"
            onClick={() => runSingle(algorithm.key)}
            disabled={busy !== null}
            className="rounded-full border border-white/15 bg-white/5 px-3 py-1.5 font-mono text-xs text-slate-200 transition hover:border-cyan-400/60 hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === algorithm.key ? "running…" : algorithm.label}
          </button>
        ))}
      </div>

      {error && (
        <p className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">
          {error}
        </p>
      )}

      {!busy && !benchmark && !solve && (
        <p className="mt-6 rounded-xl border border-dashed border-white/15 px-4 py-8 text-center text-sm text-slate-400">
          Pick an algorithm or run the full benchmark. Suggested first call:{" "}
          <button type="button" onClick={runBenchmark} className="text-cyan-300 underline decoration-dotted">
            benchmark all five
          </button>
          .
        </p>
      )}

      {busy && (
        <p className="mt-6 animate-pulse rounded-xl border border-cyan-400/30 bg-cyan-400/5 px-4 py-8 text-center font-mono text-sm text-cyan-200">
          solving constraint model in python…
        </p>
      )}

      {benchmark && !busy && (
        <div className="mt-6 space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "feasible algorithms", value: `${benchmark.summary.feasibleAlgorithms}/${benchmark.summary.totalAlgorithms}` },
              { label: "best fairness", value: benchmark.summary.bestFairness.toFixed(1) },
              { label: "best algorithm", value: benchmark.summary.bestAlgorithm ?? "—" },
              { label: "round trip", value: elapsed !== null ? `${numberFormat.format(elapsed)} ms` : "—" },
            ].map((card) => (
              <div key={card.label} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-500">{card.label}</p>
                <p className="mt-1 truncate font-mono text-base text-white" title={String(card.value)}>
                  {card.value}
                </p>
              </div>
            ))}
          </div>

          <div className="overflow-x-auto rounded-xl border border-white/10">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-white/[0.04] font-mono text-[10px] uppercase tracking-[0.16em] text-slate-400">
                <tr>
                  <th className="px-3 py-2">algorithm</th>
                  <th className="px-3 py-2">family</th>
                  <th className="px-3 py-2">hard sat.</th>
                  <th className="px-3 py-2">fairness</th>
                  <th className="px-3 py-2 text-right">runtime</th>
                  <th className="px-3 py-2 text-right">nodes / evals</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {rows.map((row) => (
                  <tr key={row.algorithm} className={row.algorithm === benchmark.summary.bestAlgorithm ? "bg-cyan-400/[0.07]" : ""}>
                    <td className="px-3 py-2.5 text-slate-100">{row.label}</td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-slate-400">{row.family}</td>
                    <td className="px-3 py-2.5">
                      <span className={row.hardSatisfactionPct >= 100 ? "text-emerald-300" : "text-rose-300"}>
                        {row.hardSatisfactionPct.toFixed(2)}%
                      </span>
                      <span className="ml-2 font-mono text-[11px] text-slate-500">
                        {row.hardViolations === 0 ? "valid" : `${row.hardViolations} violations`}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <span className={`w-9 font-mono ${fairnessTone(row.fairnessScore)}`}>{row.fairnessScore.toFixed(1)}</span>
                        <div className="w-20">
                          <Bar value={row.fairnessScore} tone={row.fairnessScore >= 75 ? "bg-emerald-400" : row.fairnessScore >= 65 ? "bg-cyan-400" : "bg-amber-400"} />
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12px] text-slate-300">{numberFormat.format(Math.round(row.runtimeMs))} ms</td>
                    <td className="px-3 py-2.5 text-right font-mono text-[12px] text-slate-400">
                      {row.nodes !== null ? numberFormat.format(row.nodes) : row.evaluations !== null ? numberFormat.format(row.evaluations) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {winner && (
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm text-slate-300">
                  Winner: <span className="font-semibold text-white">{winner.label}</span>{" "}
                  <span className="font-mono text-xs text-emerald-300">
                    {winner.report.valid ? "100% hard-valid" : `${winner.report.hardViolations} violations`}
                  </span>{" "}
                  <span className="font-mono text-xs text-slate-500">
                    {winner.report.filledPosts}/{winner.report.requiredPosts} posts
                  </span>
                </p>
                <p className="font-mono text-xs text-slate-500">seed {benchmark.meta.seed} · {benchmark.meta.days} days</p>
              </div>
              <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {Object.entries(winner.report.fairness.components).map(([key, value]) => (
                  <div key={key}>
                    <div className="flex items-center justify-between font-mono text-[11px] text-slate-400">
                      <span>{key}</span>
                      <span>{(value * 100).toFixed(1)}% dev</span>
                    </div>
                    <div className="mt-1">
                      <Bar value={100 - value * 100} tone={value < 0.25 ? "bg-emerald-400" : value < 0.5 ? "bg-cyan-400" : "bg-amber-400"} />
                    </div>
                  </div>
                ))}
              </div>
              {Object.keys(violationCounts).length > 0 && (
                <p className="mt-3 text-xs text-rose-300">
                  Violations: {Object.entries(violationCounts).map(([code, count]) => `${code} ×${count}`).join(", ")}
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {solve && !busy && (
        <div className="mt-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/[0.03] p-4">
            <div>
              <p className="text-sm font-semibold text-white">{solve.meta.algorithmLabel}</p>
              <p className="font-mono text-xs text-slate-400">
                status {solve.meta.status} · {numberFormat.format(Math.round(solve.meta.runtimeMs))} ms engine time
                {elapsed !== null ? ` · ${numberFormat.format(elapsed)} ms round trip` : ""}
              </p>
            </div>
            <div className="text-right">
              <p className={solve.solution.valid ? "text-sm font-semibold text-emerald-300" : "text-sm font-semibold text-rose-300"}>
                {solve.solution.valid ? "100% hard-constraint valid" : `${solve.solution.hardViolations} hard violations`}
              </p>
              <p className="font-mono text-xs text-slate-400">
                {solve.solution.filledPosts}/{solve.solution.requiredPosts} posts filled
              </p>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-500">fairness score</p>
              <p className={`mt-1 font-mono text-3xl ${fairnessTone(solve.solution.fairness.score)}`}>
                {solve.solution.fairness.score.toFixed(1)}
                <span className="ml-2 text-xs text-slate-400">/ 100 · {solve.solution.fairness.band}</span>
              </p>
              <div className="mt-3 space-y-2">
                {Object.entries(solve.solution.fairness.components).map(([key, value]) => (
                  <div key={key}>
                    <div className="flex justify-between font-mono text-[11px] text-slate-400">
                      <span>{key}</span>
                      <span>deviation {(value * 100).toFixed(1)}%</span>
                    </div>
                    <Bar value={100 - value * 100} />
                  </div>
                ))}
              </div>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-500">shift spread</p>
              <ul className="mt-2 space-y-1 text-sm text-slate-300">
                {Object.entries(solve.solution.fairness.spread).map(([key, value]) => (
                  <li key={key} className="flex justify-between border-b border-white/5 pb-1">
                    <span className="capitalize">{key}</span>
                    <span className="font-mono text-slate-400">max − min = {value}</span>
                  </li>
                ))}
                <li className="flex justify-between pt-1">
                  <span>Ideal / nurse</span>
                  <span className="font-mono text-slate-400">
                    {solve.solution.fairness.ideal.shifts} shifts · {solve.solution.fairness.ideal.nights} nights
                  </span>
                </li>
              </ul>
              <p className="mt-3 font-mono text-[11px] leading-relaxed text-slate-500">
                nights: {Object.entries(solve.solution.fairness.nightDistribution).map(([count, nurses]) => `${count}×${nurses}`).join("  ")}
              </p>
            </div>
          </div>

          {solve.meta.notes.length > 0 && (
            <ul className="space-y-1 rounded-xl border border-white/10 bg-slate-950/40 p-4 text-xs text-slate-400">
              {solve.meta.notes.map((note) => (
                <li key={note} className="flex gap-2">
                  <span className="text-cyan-400">›</span>
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

    </section>
  );
}
