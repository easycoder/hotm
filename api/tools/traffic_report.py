"""Print the traffic table and translation use.

    cd api && .venv/bin/python tools/traffic_report.py
    HOTM_DB=/srv/hotm/data/hotm.db .venv/bin/python tools/traffic_report.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, usage  # noqa: E402


def megabytes(value: int) -> str:
    return f"{value / (1024 * 1024):.1f} MB"


def main() -> int:
    with db.connect() as conn:
        data = usage.report(conn)

    today = data["today"]
    month = data["month"]
    print(f"Today {today['day']}: {today['requests']:,} requests, {megabytes(today['bytes'])}")
    for row in today["routes"][:12]:
        print(f"  {row['count']:>7,}  {row['status']:<3}  {row['route']}")

    print(f"\nThis month: {month['requests']:,} requests, {megabytes(month['bytes'])}")
    print("\nLast 30 days:")
    for row in data["daily"][-30:]:
        print(f"  {row['day']}  {row['requests']:>7,}  {megabytes(row['bytes']):>10}")

    translation = data["translation"]
    print(
        f"\nTranslation {translation['month']}: "
        f"{translation['characters']:,} of {translation['free_tier']:,} characters "
        f"({translation['fraction']:.0%})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
