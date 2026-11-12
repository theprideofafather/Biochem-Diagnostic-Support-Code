"""Respiratory panel, and comment rules checked against published guidance (D-143).

Adds 'respiratory' to the panel enum. Comment rules gain a review basis: 'expert' (every rule so
far) or 'published_guidance', with the date the guidance check was made. A guidance-checked rule
never carries an expert reviewer.

Revision ID: c3e9a41f7b20
Revises: 5b8e2c1d9f40
Create Date: 2026-11-10 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e9a41f7b20'
down_revision: Union[str, Sequence[str], None] = '5b8e2c1d9f40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACTIVE_OLD = "NOT is_active OR (expert_reviewed_by IS NOT NULL AND expert_reviewed_at IS NOT NULL)"
ACTIVE_NEW = ("NOT is_active OR (review_basis = 'expert' AND expert_reviewed_by IS NOT NULL"
              " AND expert_reviewed_at IS NOT NULL) OR (review_basis = 'published_guidance'"
              " AND guidance_checked_at IS NOT NULL)")


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE panel ADD VALUE IF NOT EXISTS 'respiratory'")
    review_basis = sa.Enum('expert', 'published_guidance', name='review_basis')
    review_basis.create(op.get_bind())
    op.add_column('insight_rules', sa.Column('review_basis', review_basis, server_default='expert',
                                             nullable=False))
    op.add_column('insight_rules', sa.Column('guidance_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f('ck_insight_rules_active_only_if_reviewed'), 'insight_rules', type_='check')
    op.create_check_constraint(op.f('ck_insight_rules_active_only_if_reviewed'), 'insight_rules', ACTIVE_NEW)
    op.create_check_constraint(op.f('ck_insight_rules_guidance_rule_has_no_expert'), 'insight_rules',
                               "review_basis = 'expert' OR (expert_reviewed_by IS NULL AND expert_reviewed_at IS NULL)")
    op.create_check_constraint(op.f('ck_insight_rules_expert_rule_has_no_guidance_check'), 'insight_rules',
                               "review_basis = 'published_guidance' OR guidance_checked_at IS NULL")


def downgrade() -> None:
    """Downgrade schema. Guidance-checked rules are switched off first, since the old schema only
    allows expert-reviewed rules to be active; the rows and their comments stay. The 'respiratory'
    panel value stays too: PostgreSQL can't drop an enum value."""
    op.execute("UPDATE insight_rules SET is_active = false WHERE review_basis = 'published_guidance'")
    op.drop_constraint(op.f('ck_insight_rules_expert_rule_has_no_guidance_check'), 'insight_rules', type_='check')
    op.drop_constraint(op.f('ck_insight_rules_guidance_rule_has_no_expert'), 'insight_rules', type_='check')
    op.drop_constraint(op.f('ck_insight_rules_active_only_if_reviewed'), 'insight_rules', type_='check')
    op.create_check_constraint(op.f('ck_insight_rules_active_only_if_reviewed'), 'insight_rules', ACTIVE_OLD)
    op.drop_column('insight_rules', 'guidance_checked_at')
    op.drop_column('insight_rules', 'review_basis')
    sa.Enum(name='review_basis').drop(op.get_bind())
