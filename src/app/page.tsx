import EngineConsole from "@/components/EngineConsole";

const ALGORITHM_CARDS = [
  {
    key: "plain_backtracking",
    title: "Plain Backtracking",
    tag: "exact CSP",
    complexity: "O(b^d) worst case",
    body: "Chronological DFS over every post with a consistency check against the partial roster. Fast to explain, fragile under tight labour rules.",
    accent: "from-slate-500/20 to-slate-500/0",
  },
  {
    key: "backtracking_fc_lcv",
    title: "Backtracking + Constraint Propagation",
    tag: "exact CSP · FC + LCV",
    complexity: "MRV + LCV + forward checking",
    body: "Prunes rest-transition, run-length, cap and ward-capacity domains before descending. Returns a 100% hard-valid roster in ~150 nodes.",
    accent: "from-emerald-500/20 to-emerald-500/0",
  },
  {
    key: "hill_climbing",
    title: "Steepest-Ascent Hill Climbing",
    tag: "local search",
    complexity: "bounded steepest ascent",
    body: "Scans every feasible neighbour of a post block (re-assign or same-day swap) and only accepts strict improvements, with random-restart kicks.",
    accent: "from-cyan-500/20 to-cyan-500/0",
  },
  {
    key: "genetic_algorithm",
    title: "Genetic Algorithm",
    tag: "evolutionary",
    complexity: "population 30 · day-block crossover",
    body: "Tournament selection, day-block crossover, swap-aware mutation, elitism and a memetic polish step on the champion roster.",
    accent: "from-indigo-500/20 to-indigo-500/0",
  },
  {
    key: "simulated_annealing",
    title: "Simulated Annealing",
    tag: "local search",
    complexity: "geometric cooling + reheat",
    body: "Accepts temporary worsening moves to trade night and weekend load between nurses, then freezes into a greedy descent.",
    accent: "from-fuchsia-500/20 to-fuchsia-500/0",
  },
];

const HARD_CONSTRAINTS = [
  ["H1", "Full coverage", "Every (day, ward, shift) post is filled — 154 posts per cycle."],
  ["H2", "Skill mix", "Ward assignment + clinical skill + a charge-qualified nurse on every morning shift."],
  ["H3", "Approved leave", "No assignment on an approved unavailable day."],
  ["H4", "One shift per day", "A nurse works at most one shift per calendar day."],
  ["H5", "Minimum rest", "≥ 11h between shifts ⇒ Night→Morning/Evening and Evening→Morning are forbidden."],
  ["H6", "Consecutive days", "≤ 5 consecutive working days."],
  ["H7", "Consecutive nights", "≤ 3 consecutive night shifts."],
  ["H8", "Workload cap", "≤ 8 shifts per nurse per 14-day cycle (contract-aware)."],
  ["H9", "Night cap", "≤ 3 nights per nurse per cycle."],
  ["H10", "Weekend cap", "≤ 4 weekend shifts per nurse."],
  ["H11", "Weekly rest", "≥ 1 rest day in every rolling 7-day window."],
];

const API_ROUTES = [
  {
    method: "GET",
    path: "/api/roster/health",
    description: "Python engine liveness, version, available algorithms.",
    curl: "curl -s localhost:3000/api/roster/health",
  },
  {
    method: "GET",
    path: "/api/roster/problem",
    description: "Full instance: wards, 27 nurses, 154 posts, constraint catalogue, rest matrix.",
    curl: "curl -s localhost:3000/api/roster/problem",
  },
  {
    method: "GET",
    path: "/api/roster/algorithms",
    description: "Algorithm metadata, hard/soft constraint catalogue, transition matrix.",
    curl: "curl -s localhost:3000/api/roster/algorithms",
  },
  {
    method: "POST",
    path: "/api/roster/solve",
    description: "Run one algorithm → validated roster, calendar grid, nurse stats, fairness report.",
    curl: `curl -s localhost:3000/api/roster/solve -H 'content-type: application/json' \\\n  -d '{"algorithm":"hill_climbing","seed":7}'`,
  },
  {
    method: "POST",
    path: "/api/roster/benchmark",
    description: "Run all algorithms on the same instance and return the comparison table + winner.",
    curl: `curl -s localhost:3000/api/roster/benchmark -H 'content-type: application/json' \\\n  -d '{"seed":7}'`,
  },
  {
    method: "POST",
    path: "/api/roster/validate",
    description: "Validate an external roster (list of {post, nurse}) and return violations + fairness.",
    curl: `curl -s localhost:3000/api/roster/validate -H 'content-type: application/json' \\\n  -d '{"assignments":[{"post":0,"nurse":"N01"}]}'`,
  },
];

const FILE_MAP = [
  ["backend/models.py", "Wards, nurses, posts, constraint config, serialisation."],
  ["backend/data.py", "Deterministic hospital instance: 3 wards, 27 nurses, leases."],
  ["backend/constraints.py", "11 hard constraints, violation engine, fairness score, fast evaluator."],
  ["backend/solvers/csp.py", "Plain backtracking + FC/MRV/LCV propagation solver."],
  ["backend/solvers/hill_climbing.py", "Steepest-ascent local search with swap moves."],
  ["backend/solvers/genetic.py", "Genetic algorithm (day-block crossover, memetic polish)."],
  ["backend/solvers/annealing.py", "Simulated annealing with reheats."],
  ["backend/engine.py", "Algorithm registry, calendar builder, benchmark + validation services."],
  ["backend/server.py", "Zero-dependency HTTP JSON API (stdlib http.server)."],
  ["backend/cli.py", "solve / benchmark / validate / selftest / serve commands."],
  ["backend/tests/test_engine.py", "9 unittest cases over constraints, solvers and payloads."],
];

export default function Home() {
  return (
    <main className="min-h-screen bg-[#060d18] text-slate-200">
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(60rem_40rem_at_15%_-10%,rgba(14,165,233,0.16),transparent),radial-gradient(50rem_30rem_at_100%_0%,rgba(16,185,129,0.12),transparent)]" />
      <div className="relative mx-auto max-w-6xl px-5 py-10 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-400/40 bg-cyan-400/10 font-mono text-lg text-cyan-300">
              ⚕
            </div>
            <div>
              <p className="font-mono text-sm text-white">roster-engine</p>
              <p className="font-mono text-[11px] text-slate-500">python 3.11 · zero dependencies</p>
            </div>
          </div>
          <nav className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-slate-400">
            <a href="#console" className="rounded-full border border-white/10 px-3 py-1.5 transition hover:border-cyan-400/60 hover:text-white">
              live console
            </a>
            <a href="#algorithms" className="rounded-full border border-white/10 px-3 py-1.5 transition hover:border-cyan-400/60 hover:text-white">
              algorithms
            </a>
            <a href="#constraints" className="rounded-full border border-white/10 px-3 py-1.5 transition hover:border-cyan-400/60 hover:text-white">
              constraints
            </a>
            <a href="#api" className="rounded-full border border-white/10 px-3 py-1.5 transition hover:border-cyan-400/60 hover:text-white">
              api
            </a>
          </nav>
        </header>

        <section className="mt-12 max-w-3xl">
          <p className="font-mono text-[11px] uppercase tracking-[0.28em] text-cyan-300/80">
            smart hospital · nurse &amp; shift roster optimizer
          </p>
          <h1 className="mt-3 text-4xl font-semibold leading-tight text-white sm:text-5xl">
            A Python constraint-optimization backend for a{" "}
            <span className="bg-gradient-to-r from-cyan-300 to-emerald-300 bg-clip-text text-transparent">14-day nurse roster</span>.
          </h1>
          <p className="mt-4 text-base leading-relaxed text-slate-400">
            Three wards, three shifts, 27 nurses, 154 posts and 11 labour constraints. The backend
            ships two complete CSP solvers and three metaheuristics, validates every roster against
            the same constraint engine, and scores fairness across night and weekend shifts.
          </p>
          <div className="mt-6 flex flex-wrap gap-2 font-mono text-[11px]">
            {["100% hard-constraint validation", "FC + MRV + LCV propagation", "hill climbing · GA · annealing", "stdlib HTTP API + CLI", "9 unit tests"].map((badge) => (
              <span key={badge} className="rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-slate-300">
                {badge}
              </span>
            ))}
          </div>
        </section>

        <div className="mt-10">
          <EngineConsole />
        </div>

        <section id="algorithms" className="mt-14">
          <div className="flex items-end justify-between gap-4">
            <div>
              <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">solver stack</p>
              <h2 className="mt-1 text-2xl font-semibold text-white">Four algorithm families, one model</h2>
            </div>
            <p className="hidden max-w-sm text-right text-sm text-slate-500 sm:block">
              All solvers share the same post encoding and validation, so their outputs are directly
              comparable.
            </p>
          </div>
          <div className="mt-5 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {ALGORITHM_CARDS.map((card) => (
              <article key={card.key} className={`rounded-2xl border border-white/10 bg-gradient-to-b ${card.accent} p-4`}>
                <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.16em] text-slate-400">
                  <span>{card.tag}</span>
                  <span className="text-cyan-300/80">{card.key}</span>
                </div>
                <h3 className="mt-2 text-lg font-semibold text-white">{card.title}</h3>
                <p className="mt-1 font-mono text-[11px] text-cyan-200/80">{card.complexity}</p>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{card.body}</p>
              </article>
            ))}
            <article className="rounded-2xl border border-dashed border-white/15 p-4">
              <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-slate-500">fairness objective</p>
              <h3 className="mt-2 text-lg font-semibold text-white">Hard validity is binary</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-400">
                Fairness is a weighted equity index: nights 45%, workload 30%, weekends 15%, shift
                preference 10%. It is reported separately from the hard-constraint pass rate so a
                roster can never hide a labour violation behind a good score.
              </p>
            </article>
          </div>
        </section>

        <section id="constraints" className="mt-14">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">model</p>
          <h2 className="mt-1 text-2xl font-semibold text-white">Hard constraints, checked on every roster</h2>
          <div className="mt-5 overflow-hidden rounded-2xl border border-white/10">
            <table className="w-full text-left text-sm">
              <thead className="bg-white/[0.04] font-mono text-[10px] uppercase tracking-[0.16em] text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">id</th>
                  <th className="px-4 py-2.5">constraint</th>
                  <th className="px-4 py-2.5">encoding</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {HARD_CONSTRAINTS.map(([id, name, detail]) => (
                  <tr key={id}>
                    <td className="px-4 py-2 font-mono text-[11px] text-emerald-300">{id}</td>
                    <td className="px-4 py-2 whitespace-nowrap text-slate-200">{name}</td>
                    <td className="px-4 py-2 text-slate-400">{detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section id="api" className="mt-14">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">http surface</p>
          <h2 className="mt-1 text-2xl font-semibold text-white">JSON endpoints</h2>
          <div className="mt-5 space-y-3">
            {API_ROUTES.map((route) => (
              <div key={route.path} className="rounded-2xl border border-white/10 bg-white/[0.02] p-4">
                <div className="flex flex-wrap items-center gap-3">
                  <span className={`rounded px-2 py-0.5 font-mono text-[10px] ${route.method === "GET" ? "bg-emerald-400/15 text-emerald-300" : "bg-cyan-400/15 text-cyan-300"}`}>
                    {route.method}
                  </span>
                  <code className="font-mono text-sm text-white">{route.path}</code>
                </div>
                <p className="mt-2 text-sm text-slate-400">{route.description}</p>
                <pre className="mt-2 overflow-x-auto rounded-lg border border-white/5 bg-slate-950/70 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                  {route.curl}
                </pre>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate-500">
            The same engine runs independently of Next.js:{" "}
            <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[12px] text-cyan-200">python3 -m backend.cli serve --port 8000</code>{" "}
            exposes identical endpoints from the standard library HTTP server.
          </p>
        </section>

        <section className="mt-14 grid gap-4 lg:grid-cols-[3fr_2fr]">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">implementation</p>
            <h2 className="mt-1 text-2xl font-semibold text-white">Backend module map</h2>
            <ul className="mt-4 divide-y divide-white/5 rounded-2xl border border-white/10 bg-white/[0.02]">
              {FILE_MAP.map(([file, description]) => (
                <li key={file} className="flex flex-col gap-1 px-4 py-2.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6">
                  <code className="font-mono text-[12px] text-cyan-200">{file}</code>
                  <span className="text-sm text-slate-400 sm:max-w-[58%] sm:text-right">{description}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-cyan-300/80">local usage</p>
            <h2 className="mt-1 text-2xl font-semibold text-white">Commands</h2>
            <pre className="mt-4 overflow-x-auto rounded-2xl border border-white/10 bg-slate-950/70 p-4 font-mono text-[12px] leading-6 text-slate-300">
{`# run the tests
python3 -m backend.cli selftest

# solve one algorithm (JSON to stdout)
python3 -m backend.cli solve \\
  --algorithm backtracking_fc_lcv --pretty

# compare all five algorithms
python3 -m backend.cli benchmark --seed 7 --pretty

# validate an external roster
python3 -m backend.cli validate --input roster.json

# standalone API (no Next.js)
python3 -m backend.cli serve --port 8000`}
            </pre>
            <p className="mt-3 text-xs leading-relaxed text-slate-500">
              Constraint overrides are accepted everywhere via{" "}
              <code className="font-mono text-slate-300">{`--constraints '{"maxConsecutiveNights":2}'`}</code>, so
              policy changes need no redeploy.
            </p>
          </div>
        </section>

        <footer className="mt-14 flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-6 font-mono text-[11px] text-slate-500">
          <span>roster-engine v1.0.0 · nurse &amp; shift roster optimizer</span>
          <span>Python 3.11 · stdlib only · Next.js API bridge</span>
        </footer>
      </div>
    </main>
  );
}
