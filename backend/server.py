"""Dependency-free HTTP JSON API (Python standard library only).

Run with:  python3 -m backend.cli serve --host 0.0.0.0 --port 8000

Endpoints
---------
GET  /health              liveness probe
GET  /api/algorithms      algorithm + constraint metadata
GET  /api/problem         full instance definition (wards, nurses, posts)
POST /api/solve           {"algorithm": "...", "seed": 7, "constraints": {...}}
POST /api/benchmark       {"algorithms": [...], "seed": 7}
POST /api/validate        {"assignments": [{"post": 0, "nurse": "N01"}, ...]}
"""

from __future__ import annotations

import json
import platform
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple

from . import ENGINE_NAME, __version__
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
from .models import ConstraintConfig

MAX_BODY_BYTES = 2 * 1024 * 1024


def _json_body(handler: BaseHTTPRequestHandler) -> Dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    if length > MAX_BODY_BYTES:
        raise ValueError("request body too large")
    raw = handler.rfile.read(length)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid JSON body: {error}") from error
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    return payload


class RosterRequestHandler(BaseHTTPRequestHandler):
    server_version = f"SmartRosterEngine/{__version__}"
    protocol_version = "HTTP/1.1"

    # -- plumbing ---------------------------------------------------------
    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:  # keep stdout clean for CLI use
        return

    # -- routes -----------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        try:
            if path in ("/health", "/api/health", "/"):
                self._respond(
                    200,
                    {
                        "ok": True,
                        "engine": ENGINE_NAME,
                        "version": __version__,
                        "python": platform.python_version(),
                        "algorithms": ALGORITHM_ORDER,
                        "endpoints": [
                            "/health",
                            "/api/algorithms",
                            "/api/problem",
                            "/api/solve",
                            "/api/benchmark",
                            "/api/validate",
                        ],
                    },
                )
                return
            if path == "/api/algorithms":
                self._respond(
                    200,
                    {
                        "algorithms": algorithm_catalogue(),
                        "constraints": constraint_catalogue(),
                        "transitions": explain_transitions(ConstraintConfig().min_rest_hours),
                    },
                )
                return
            if path == "/api/problem":
                self._respond(200, problem_payload())
                return
            self._respond(404, {"error": f"unknown path {path}"})
        except Exception as error:  # pragma: no cover
            self._respond(500, {"error": str(error), "trace": traceback.format_exc(limit=3)})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        try:
            body = _json_body(self)
            if path == "/api/solve":
                overrides = body.get("constraints")
                self._respond(
                    200,
                    solve(
                        algorithm=str(body.get("algorithm") or "backtracking_fc_lcv"),
                        seed=int(body.get("seed") if body.get("seed") is not None else 7),
                        overrides=overrides if isinstance(overrides, dict) else None,
                        time_limit_ms=body.get("timeLimitMs"),
                    ),
                )
                return
            if path == "/api/benchmark":
                algorithms = body.get("algorithms")
                if isinstance(algorithms, str):
                    algorithms = [item.strip() for item in algorithms.split(",") if item.strip()]
                if not isinstance(algorithms, list) or not algorithms:
                    algorithms = None
                overrides = body.get("constraints")
                self._respond(
                    200,
                    benchmark(
                        algorithms=algorithms,
                        seed=int(body.get("seed") if body.get("seed") is not None else 7),
                        overrides=overrides if isinstance(overrides, dict) else None,
                    ),
                )
                return
            if path == "/api/validate":
                assignments = body.get("assignments") or body.get("roster") or []
                if not isinstance(assignments, list):
                    raise ValueError("assignments must be a list")
                overrides = body.get("constraints")
                self._respond(
                    200,
                    validate_roster(
                        assignments, overrides if isinstance(overrides, dict) else None
                    ),
                )
                return
            self._respond(404, {"error": f"unknown path {path}"})
        except ValueError as error:
            self._respond(400, {"error": str(error)})
        except Exception as error:  # pragma: no cover
            self._respond(500, {"error": str(error), "trace": traceback.format_exc(limit=3)})


def make_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), RosterRequestHandler)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    httpd = make_server(host, port)
    print(f"{ENGINE_NAME} v{__version__} listening on http://{host}:{port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":  # pragma: no cover
    serve()
