"""Upload one report file into the database from the command line, through the same code as the
upload screen (D-040).

Prints the outcome. Exit code 0 when the file was stored (even partly), 1 when it was refused or
failed, so a batch of files can be checked.

Usage (from the repo root, with the backend virtual environment):
    backend/.venv/Scripts/python scripts/load_file.py data/synthetic/l1_seed42/report.csv --as scientist@example.org
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import func, select  # noqa: E402

from app.db import new_session  # noqa: E402
from app.models import Flag, FlagType, Insight, LabReport, Severity, TestResult, UploadStatus  # noqa: E402
from app.services.uploads import UploadRejected, save_upload  # noqa: E402
from app.services.users import find_user  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--as", dest="email", required=True, help="the user recorded as uploading the file")
    args = parser.parse_args()

    with new_session() as session, session.begin():
        user = find_user(session, args.email)
        if user is None:
            sys.exit(f"No user {args.email}; create one with scripts/create_user.py")
        try:
            upload = save_upload(session, args.file.name, args.file.read_bytes(), user)
        except UploadRejected as error:
            sys.exit(f"Refused: {error}")
        flags = dict(session.execute(
            select(Flag.flag_type, func.count()).join(TestResult).join(LabReport)
            .where(LabReport.upload_id == upload.id).group_by(Flag.flag_type)).all())
        critical = session.scalar(
            select(func.count()).select_from(Flag).join(TestResult).join(LabReport)
            .where(LabReport.upload_id == upload.id, Flag.severity == Severity.CRITICAL))
        insights = session.scalar(
            select(func.count()).select_from(Insight).join(LabReport).where(LabReport.upload_id == upload.id))

    print(f"Upload {upload.id} ({upload.layout or 'no layout'}): {upload.status}")
    if upload.status is UploadStatus.FAILED:
        print(f"  {upload.error}")
        sys.exit(1)
    print(f"  stored {upload.accepted_count} results; to review {upload.quarantined_count}; "
          f"out of scope {upload.out_of_scope_count}; duplicates kept once {upload.duplicate_count}")
    print(f"  flags: {flags.get(FlagType.RANGE, 0)} range ({critical} critical), {flags.get(FlagType.DELTA, 0)} delta, "
          f"{flags.get(FlagType.TREND, 0)} trend; comments: {insights}")


if __name__ == "__main__":
    main()
