"""Smart Hospital Nurse & Shift Roster Optimizer - Python backend package.

The package is intentionally dependency-free (Python 3.10+) so it can run inside
any sandbox / container without installing third-party packages.

Public entry points:
    python3 -m backend.cli serve          # HTTP JSON API (stdlib http.server)
    python3 -m backend.cli solve ...      # single solver run -> JSON
    python3 -m backend.cli benchmark ...  # compare all 4 algorithms -> JSON
    python3 -m backend.cli selftest       # constraint + solver smoke tests
"""

__version__ = "1.0.0"
ENGINE_NAME = "smart-roster-engine"
