"""Command line interface for the rostering engine.

All commands print a single JSON document to stdout so the engine can be shelled
out to from other services (the Next.js API proxy does exactly that).

Examples
--------
    python3 -m backend.cli problem --pretty
    python3 -m backend.cli solve --algorithm backtracking_fc_lcv
    python3 -m backend.cli solve --algorithm hill_climbing --seed 11
    python3 -m backend.cli benchmark --seed 7
    python3 -m backend.cli validate --input roster.json
    python3 -m backend.cli serve --port 8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

from . import __version__
from .engine import (
    ALGORITHM_ORDER,
    algorithm_catalogue,
    benchmark,
    constraint_catalogue,
    explain_transitions,
    problem_payload,
    solve,
    validate_roster,
)


def _read_payload(raw: Optional[str]) -> Dict[str, Any]:
    if not raw or raw == "-":
        data = sys.stdin.read()
    elif os.path.isfile(raw):
        with open(raw, "r", encoding="utf-8") as handle:
            data = handle.read()
    else:
        data = raw
    data = (data or "").strip()
    if not data:
        return {}
    try:
        return json.loads(data)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON input: {error}") from error


def _print(payload: Any, pretty: bool) -> None:
    if pretty:
        json.dump(payload, sys.stdout, indent=2, default=str)
    else:
        json.dump(payload, sys.stdout, separators=(",", ":"), default=str)
    sys.stdout.write("\n")
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m backend.cli",
        description="Smart Hospital Nurse & Shift Roster Optimizer (Python backend).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    solve_cmd = sub.add_parser("solve", help="run one algorithm")
    solve_cmd.add_argument("--algorithm", default="backtracking_fc_lcv", choices=ALGORITHM_ORDER)
    solve_cmd.add_argument("--seed", type=int, default=7)
    solve_cmd.add_argument("--constraints", default=None, help="JSON constraint overrides")
    solve_cmd.add_argument("--input", default=None, help="JSON body file/string ('-' = stdin)")
    solve_cmd.add_argument("--time-limit-ms", type=int, default=None)
    solve_cmd.add_argument("--pretty", action="store_true")

    bench_cmd = sub.add_parser("benchmark", help="compare all algorithms")
    bench_cmd.add_argument("--algorithms", default=",".join(ALGORITHM_ORDER))
    bench_cmd.add_argument("--seed", type=int, default=7)
    bench_cmd.add_argument("--constraints", default=None, help="JSON constraint overrides")
    bench_cmd.add_argument("--input", default=None, help="JSON body file/string ('-' = stdin)")
    bench_cmd.add_argument("--pretty", action="store_true")

    problem_cmd = sub.add_parser("problem", help="print the instance definition")
    problem_cmd.add_argument("--constraints", default=None)
    problem_cmd.add_argument("--pretty", action="store_true")

    validate_cmd = sub.add_parser("validate", help="validate an external roster")
    validate_cmd.add_argument("--input", default="-", help="JSON body file/string ('-' = stdin)")
    validate_cmd.add_argument("--constraints", default=None)
    validate_cmd.add_argument("--pretty", action="store_true")

    transitions_cmd = sub.add_parser("transitions", help="print the rest-hour transition matrix")
    transitions_cmd.add_argument("--min-rest-hours", type=int, default=11)
    transitions_cmd.add_argument("--pretty", action="store_true")

    selftest_cmd = sub.add_parser("selftest", help="run the engine test suite")
    selftest_cmd.add_argument("--pretty", action="store_true")

    health_cmd = sub.add_parser("health", help="engine health / version metadata")
    health_cmd.add_argument("--pretty", action="store_true")

    serve_cmd = sub.add_parser("serve", help="start the HTTP JSON API")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "solve":
            body = _read_payload(args.input) if args.input else {}
            overrides = body.get("constraints") or (_read_payload(args.constraints) if args.constraints else None)
            algorithm = body.get("algorithm") or args.algorithm
            seed = int(body.get("seed") or args.seed)
            time_limit = args.time_limit_ms
            if time_limit is None and body.get("timeLimitMs") is not None:
                time_limit = int(body["timeLimitMs"])
            _print(
                solve(
                    algorithm=str(algorithm),
                    seed=seed,
                    overrides=overrides,
                    time_limit_ms=time_limit,
                ),
                args.pretty,
            )
            return 0
        if args.command == "benchmark":
            body = _read_payload(args.input) if args.input else {}
            overrides = body.get("constraints") or (_read_payload(args.constraints) if args.constraints else None)
            raw_algorithms = body.get("algorithms") or args.algorithms
            algorithms = [item.strip() for item in str(raw_algorithms).split(",") if item.strip()]
            seed = int(body.get("seed") or args.seed)
            _print(benchmark(algorithms=algorithms, seed=seed, overrides=overrides), args.pretty)
            return 0
        if args.command == "problem":
            overrides = _read_payload(args.constraints) if args.constraints else None
            from .data import build_problem
            from .models import ConstraintConfig

            problem = build_problem(ConstraintConfig.from_dict(overrides))
            payload = problem_payload(problem)
            payload["algorithmCatalogue"] = algorithm_catalogue()
            payload["constraintCatalogue"] = constraint_catalogue()
            _print(payload, args.pretty)
            return 0
        if args.command == "validate":
            body = _read_payload(args.input)
            overrides = body.get("constraints") or (_read_payload(args.constraints) if args.constraints else None)
            assignments = body.get("assignments") or body.get("roster") or []
            if not isinstance(assignments, list):
                raise ValueError("assignments must be a list of {post, nurse} objects")
            _print(validate_roster(assignments, overrides), args.pretty)
            return 0
        if args.command == "transitions":
            _print(explain_transitions(args.min_rest_hours), args.pretty)
            return 0
        if args.command == "health":
            import platform

            from . import ENGINE_NAME

            _print(
                {
                    "ok": True,
                    "engine": ENGINE_NAME,
                    "engineVersion": __version__,
                    "python": platform.python_version(),
                    "algorithms": ALGORITHM_ORDER,
                },
                args.pretty,
            )
            return 0
        if args.command == "selftest":
            import unittest

            loader = unittest.TestLoader()
            suite = loader.loadTestsFromName("backend.tests.test_engine")
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            _print(
                {
                    "ok": result.wasSuccessful(),
                    "testsRun": result.testsRun,
                    "failures": len(result.failures),
                    "errors": len(result.errors),
                },
                args.pretty,
            )
            return 0 if result.wasSuccessful() else 1
        if args.command == "serve":
            from .server import serve

            serve(args.host, args.port)
            return 0
    except BrokenPipeError:  # pragma: no cover - shell piping
        return 0
    except Exception as error:  # surface a JSON error instead of a traceback
        json.dump(
            {"error": str(error), "type": type(error).__name__},
            sys.stdout,
            separators=(",", ":"),
            default=str,
        )
        sys.stdout.write("\n")
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
