"""The AI assistant's conversations and messages (D-144).

Revision ID: d81f2a6c4e93
Revises: c3e9a41f7b20
Create Date: 2026-11-10 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd81f2a6c4e93'
down_revision: Union[str, Sequence[str], None] = 'c3e9a41f7b20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'ai_conversations',
        sa.Column('patient_id', sa.BigInteger(), nullable=False),
        sa.Column('started_by', sa.BigInteger(), nullable=False),
        sa.Column('model', sa.Text(), nullable=False),
        sa.Column('context', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint('length(context) > 0 AND length(model) > 0',
                           name=op.f('ck_ai_conversations_context_and_model')),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name=op.f('fk_ai_conversations_patient_id_patients')),
        sa.ForeignKeyConstraint(['started_by'], ['users.id'], name=op.f('fk_ai_conversations_started_by_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_conversations')),
    )
    op.create_index(op.f('ix_ai_conversations_patient_id'), 'ai_conversations', ['patient_id'])
    op.create_index(op.f('ix_ai_conversations_started_by'), 'ai_conversations', ['started_by'])
    op.create_table(
        'ai_messages',
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('speaker', sa.Enum('clinician', 'assistant', name='ai_speaker'), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint('length(text) > 0', name=op.f('ck_ai_messages_text_not_empty')),
        sa.ForeignKeyConstraint(['conversation_id'], ['ai_conversations.id'],
                                name=op.f('fk_ai_messages_conversation_id_ai_conversations')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_messages')),
    )
    op.create_index('ix_ai_messages_conversation', 'ai_messages', ['conversation_id', 'id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_ai_messages_conversation', table_name='ai_messages')
    op.drop_table('ai_messages')
    op.drop_index(op.f('ix_ai_conversations_started_by'), table_name='ai_conversations')
    op.drop_index(op.f('ix_ai_conversations_patient_id'), table_name='ai_conversations')
    op.drop_table('ai_conversations')
    sa.Enum(name='ai_speaker').drop(op.get_bind())
