"""Create a user from the command line, such as the first admin, who can then add the others in the
app. The password is asked for, never passed on the command line, where it would stay in the
shell history.

Usage (from the repo root, with the backend virtual environment):
    backend/.venv/Scripts/python scripts/create_user.py admin@example.org "Full Name" admin
    echo "the password" | backend/.venv/Scripts/python scripts/create_user.py ... --password-stdin
"""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.db import new_session  # noqa: E402
from app.models import Role  # noqa: E402
from app.services.users import create_user  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("email")
    parser.add_argument("full_name")
    parser.add_argument("role", choices=[r.value for r in Role])
    parser.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    args = parser.parse_args()

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat it: ") != password:
            sys.exit("The passwords differ.")
    with new_session() as session, session.begin():
        try:
            user = create_user(session, args.email, args.full_name, Role(args.role), password)
        except ValueError as error:
            sys.exit(str(error))
        print(f"Created {user.role} {user.email} (id {user.id})")


if __name__ == "__main__":
    main()
