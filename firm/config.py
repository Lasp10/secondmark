"""Demo settings. Rename the firm here."""
from pathlib import Path

FIRM_NAME = "Northpass Finance"  # placeholder name: change before showing anyone
TAGLINE = "Finance teams for private equity portfolio companies. AI does the work. Licensed CPAs check it."
REVIEWER = "J. Alvarez, CPA"  # fictional reviewer for the demo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "ridgeline"
JOBS = ROOT / "jobs"

CLIENT = {
    "company": "Ridgeline Climate Services",
    "sponsor": "Harbor Peak Capital",
    "lender": "Cedar Ridge Credit Partners",
    "branches": {"DEN": "Denver", "BOU": "Boulder", "COS": "Colorado Springs"},
    "branch_contacts": {"COS": "Dana Whitfield, Branch Controller, Colorado Springs"},
}

PORTAL_URL = "http://127.0.0.1:5070"
PORTAL_USER = "northpass.readonly"   # fake login for the mock accounting system
PORTAL_PASS = "demo-only"
MODEL = "claude-opus-5-5"
