"""Firm-wide settings. Nothing client-specific lives here: clients are in clients/<name>/profile.yaml."""
from pathlib import Path

FIRM_NAME = "Northpass Finance"  # placeholder name: change before showing anyone
TAGLINE = "A portfolio finance firm for private equity."
REVIEWER = "J. Alvarez, CPA"  # fictional reviewer for the demo
TODAY = "2026-12-14"

ROOT = Path(__file__).resolve().parent
CLIENTS = ROOT / "clients"
JOBS = ROOT / "jobs"

MODEL = "claude-opus-5-5"
EFFORT = {"desk": "low", "lead": "high", "reviewer": "high"}
MAX_STEPS = {"lead": 160, "reviewer": 60}
MAX_COST_USD = 40.0  # per job, across all agents

# Demo only: release drafted emails automatically after this many seconds (None = a person must release them)
DEMO_AUTO_RELEASE_SECONDS = 5
