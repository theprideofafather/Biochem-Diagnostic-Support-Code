"""Coded tests' answers and the wordings labs print for them (D-145).

Revision ID: e47b3c9d2a15
Revises: d81f2a6c4e93
Create Date: 2026-11-11 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e47b3c9d2a15'
down_revision: Union[str, Sequence[str], None] = 'd81f2a6c4e93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'coded_answers',
        sa.Column('biomarker_id', sa.BigInteger(), nullable=False),
        sa.Column('rank', sa.SmallInteger(), nullable=False),
        sa.Column('label', sa.Text(), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint('rank >= 1', name=op.f('ck_coded_answers_rank_positive')),
        sa.ForeignKeyConstraint(['biomarker_id'], ['biomarkers.id'], name=op.f('fk_coded_answers_biomarker_id_biomarkers')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_coded_answers')),
        sa.UniqueConstraint('biomarker_id', 'rank', name=op.f('uq_coded_answers_biomarker_id_rank')),
    )
    op.create_index(op.f('ix_coded_answers_biomarker_id'), 'coded_answers', ['biomarker_id'])
    op.create_table(
        'coded_answer_names',
        sa.Column('biomarker_id', sa.BigInteger(), nullable=False),
        sa.Column('wording', sa.Text(), nullable=False),
        sa.Column('rank', sa.SmallInteger(), nullable=True),
        sa.Column('review_reason', sa.Text(), nullable=True),
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint('(rank IS NULL) <> (review_reason IS NULL)', name=op.f('ck_coded_answer_names_rank_or_review')),
        sa.ForeignKeyConstraint(['biomarker_id'], ['biomarkers.id'],
                                name=op.f('fk_coded_answer_names_biomarker_id_biomarkers')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_coded_answer_names')),
        sa.UniqueConstraint('biomarker_id', 'wording', name=op.f('uq_coded_answer_names_biomarker_id_wording')),
    )
    op.create_index(op.f('ix_coded_answer_names_biomarker_id'), 'coded_answer_names', ['biomarker_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_coded_answer_names_biomarker_id'), table_name='coded_answer_names')
    op.drop_table('coded_answer_names')
    op.drop_index(op.f('ix_coded_answers_biomarker_id'), table_name='coded_answers')
    op.drop_table('coded_answers')
