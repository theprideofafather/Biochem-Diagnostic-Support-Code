"""Comment rules are versioned like reference ranges (D-111).

A reviewed change to a rule retires the stored row and adds the next version under the same code,
so the code is no longer unique on its own: (code, version) is, and only one row per code may be
current.

Revision ID: 5b8e2c1d9f40
Revises: 0d517219485c
Create Date: 2026-11-01 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5b8e2c1d9f40'
down_revision: Union[str, Sequence[str], None] = '0d517219485c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('insight_rules', sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint('uq_insight_rules_code', 'insight_rules', type_='unique')
    op.create_unique_constraint(op.f('uq_insight_rules_code_version'), 'insight_rules', ['code', 'version'])
    op.create_index('uq_insight_rules_current', 'insight_rules', ['code'], unique=True,
                    postgresql_where=sa.text('retired_at IS NULL'))
    op.create_check_constraint(op.f('ck_insight_rules_retired_not_active'), 'insight_rules',
                               'retired_at IS NULL OR NOT is_active')


def downgrade() -> None:
    """Downgrade schema. Refused by the database if a rule has more than one version."""
    op.drop_constraint(op.f('ck_insight_rules_retired_not_active'), 'insight_rules', type_='check')
    op.drop_index('uq_insight_rules_current', table_name='insight_rules')
    op.drop_constraint(op.f('uq_insight_rules_code_version'), 'insight_rules', type_='unique')
    op.create_unique_constraint('uq_insight_rules_code', 'insight_rules', ['code'])
    op.drop_column('insight_rules', 'retired_at')
