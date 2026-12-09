"""Bootstrap the first administrator (FR-ADMIN-2).

PowerShell, from the project root:
    uv run python scripts/create_admin.py --email admin@example.com --password '...' --name Admin
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["create-admin", *sys.argv[1:]]))
