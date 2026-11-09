"""Load the reference data in backend/seeds into the database (D-040).

Only missing rows are added. Rows that exist with other values are listed and left alone, because
an admin may have changed them on purpose; the run then exits with code 1 so it isn't missed.
With --update-ranges, a changed reference range retires the old row and adds the new one (D-002),
and a changed printed-range check is updated in place, its old values kept in the audit log (D-137);
--update-thresholds does the same for delta and trend thresholds (D-052), and --update-rules for
comment rules, which must also carry a later review date in insight_rules.json (D-111).

Usage (from the repo root, with the backend virtual environment, after `alembic upgrade head`):
    backend/.venv/Scripts/python scripts/seed_db.py --as admin@example.org
"""

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.db import new_session  # noqa: E402
from app.services.reference import seed_reference_data  # noqa: E402
from app.services.users import find_user  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--as", dest="email", required=True, help="the user recorded as making the change")
    parser.add_argument("--update-ranges", action="store_true", help="replace changed reference ranges and printed-range checks")
    parser.add_argument("--update-thresholds", action="store_true", help="replace changed delta and trend thresholds")
    parser.add_argument("--update-rules", action="store_true",
                        help="replace changed comment rules that carry a new review date")
    parser.add_argument("--seeds", type=Path, default=BACKEND_DIR / "seeds")
    args = parser.parse_args()

    with new_session() as session, session.begin():
        user = find_user(session, args.email)
        if user is None:
            sys.exit(f"No user {args.email}; create one with scripts/create_user.py")
        try:
            report = seed_reference_data(session, args.seeds, user, update_ranges=args.update_ranges,
                                         update_thresholds=args.update_thresholds, update_rules=args.update_rules)
        except ValueError as error:
            sys.exit(f"Seed files rejected, nothing changed: {error}")

    added = ", ".join(f"{count} {what}" for what, count in report.added.items()) or "nothing"
    print(f"Added {added}. Ranges replaced: {report.ranges_replaced}. Thresholds replaced: {report.thresholds_replaced}. "
          f"Rules replaced: {report.rules_replaced}. Printed-range checks updated: {report.printed_checks_updated}.")
    for difference in report.differences:
        print(f"  unchanged: {difference}")
    sys.exit(1 if report.differences else 0)


if __name__ == "__main__":
    main()
