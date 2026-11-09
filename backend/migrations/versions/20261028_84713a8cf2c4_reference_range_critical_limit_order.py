"""Reference range critical limits must face the right way even when one side of the interval is
open, e.g. random glucose (no interval) or HDL (no upper limit). Gemini review 11, R11-04.

Adding a CHECK reads the whole table under a lock; reference_ranges holds a few dozen rows, so
that is instant. Any existing row that breaks a rule makes the upgrade fail, which is wanted.

Revision ID: 84713a8cf2c4
Revises: c3794f07ee42
Create Date: 2026-10-28 16:21:22.458733

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '84713a8cf2c4'
down_revision: Union[str, Sequence[str], None] = 'c3794f07ee42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHECKS = {
    "critical_limits_order": "critical_low IS NULL OR critical_high IS NULL OR critical_low < critical_high",
    "critical_low_below_high": "critical_low IS NULL OR high IS NULL OR critical_low < high",
    "low_below_critical_high": "low IS NULL OR critical_high IS NULL OR low < critical_high",
}


def upgrade() -> None:
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_reference_ranges_{name}"), "reference_ranges", condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_reference_ranges_{name}"), "reference_ranges", type_="check")
