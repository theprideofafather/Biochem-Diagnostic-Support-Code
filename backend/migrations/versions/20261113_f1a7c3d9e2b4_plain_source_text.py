"""Source and reason text shown to users: no decision numbers, dates or notes to the project team
(review 71, C-19). Ranges, thresholds and rules change through the seed files, which version them;
unit-conversion sources and out-of-scope reasons have no version, so they are reworded here.

Revision ID: f1a7c3d9e2b4
Revises: e47b3c9d2a15
Create Date: 2026-11-13 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f1a7c3d9e2b4'
down_revision: Union[str, Sequence[str], None] = 'e47b3c9d2a15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONVERSION_SOURCES = {
    '10 / 584.66 g/mol (molar mass of bilirubin) x 1000; confirmed in expert response (D-029); Tietz page still to cite':
        '10 / 584.66 g/mol (molar mass of bilirubin) x 1000; confirmed by the consulting scientist',
    'g/dL written with "gm" for grams, as some labs print it (D-130)':
        'g/dL written with "gm" for grams, as some labs print it',
    '10 / 60.06 g/mol (molar mass of urea); D-011':
        '10 / 60.06 g/mol (molar mass of urea)',
    '10 / 28.01 g/mol (two nitrogen atoms per urea molecule); D-011':
        '10 / 28.01 g/mol (two nitrogen atoms per urea molecule)',
    '10 / 113.12 g/mol (molar mass of creatinine) x 1000; confirmed in expert response (D-029); Tietz page still to cite':
        '10 / 113.12 g/mol (molar mass of creatinine) x 1000; confirmed by the consulting scientist',
    'same unit written with a caret, as some report software prints it (D-130)':
        'same unit written with a caret, as some report software prints it',
    '10 / 386.65 g/mol (molar mass of cholesterol); confirmed in expert response (D-029); Tietz page still to cite':
        '10 / 386.65 g/mol (molar mass of cholesterol); confirmed by the consulting scientist',
    'cholesterol content; 10 / 386.65 g/mol; confirmed in expert response (D-029); Tietz page still to cite':
        'cholesterol content; 10 / 386.65 g/mol; confirmed by the consulting scientist',
    '10 / 885.45 g/mol (triolein convention); confirmed in expert response (D-029); Tietz page still to cite':
        '10 / 885.45 g/mol (triolein convention); confirmed by the consulting scientist',
    'IFCC = 10.929 x (NGSP% - 2.15) (IFCC-NGSP master equation); confirmed in expert response (D-029); Tietz page still to cite':
        'IFCC = 10.929 x (NGSP% - 2.15) (IFCC-NGSP master equation); confirmed by the consulting scientist',
    'name says IFCC: mmol/mol only (Gemini review 5; D-031)':
        'name says IFCC: mmol/mol only',
    'name says NGSP: % only; IFCC = 10.929 x (NGSP% - 2.15) (D-031)':
        'name says NGSP: % only; IFCC = 10.929 x (NGSP% - 2.15)',
    'coded result: stored as the rank of its answer, with no unit (D-145)':
        'coded result: stored as the rank of its answer, with no unit',
}

OUT_OF_SCOPE_REASONS = {
    'Not in proposal §5 panels; possible extension (D-012)':
        'Outside the panels covered; a possible extension',
    'Not in proposal §5 panels':
        'Outside the panels covered',
    'Not in proposal §5 panels; name from held-out template 6 added after the held-out run (D-094)':
        'Outside the panels covered',
    'Not in proposal §5 panels; the same name the other way round (D-094)':
        'Outside the panels covered',
    'Calculated from other results; not in proposal §5 panels':
        'Calculated from other results; outside the panels covered',
    'Post-prandial glucose is not in proposal §5 panels':
        'Post-prandial glucose is outside the panels covered',
    'Specimen not stated; only pleural fluid ADA is covered (D-143)':
        'Specimen not stated; only pleural fluid ADA is covered',
    'High-sensitivity CRP is used for cardiovascular risk, with different cut-offs (D-143)':
        'High-sensitivity CRP is used for cardiovascular risk, with different cut-offs',
    'Ultra reports "trace" results, which need their own interpretation (D-145)':
        'Ultra reports "trace" results, which need their own interpretation',
    'Culture results are not covered (D-145)':
        'Culture results are not covered',
}


def _reword(table: str, column: str, changes: dict[str, str]) -> None:
    statement = sa.text(f"UPDATE {table} SET {column} = :new WHERE {column} = :old")
    for old, new in changes.items():
        op.execute(statement.bindparams(old=old, new=new))


def upgrade() -> None:
    _reword("unit_conversions", "source", CONVERSION_SOURCES)
    _reword("out_of_scope_test_names", "reason", OUT_OF_SCOPE_REASONS)


def _back(changes: dict[str, str]) -> dict[str, str]:
    """Each new text back to an old one. Where several old reasons became one, the shortest comes
    back (the held-out note is not restored)."""
    back: dict[str, str] = {}
    for old, new in changes.items():
        if new not in back or len(old) < len(back[new]):
            back[new] = old
    return back


def downgrade() -> None:
    _reword("unit_conversions", "source", _back(CONVERSION_SOURCES))
    _reword("out_of_scope_test_names", "reason", _back(OUT_OF_SCOPE_REASONS))
