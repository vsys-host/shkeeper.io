"""Add notified_confirmations to transaction

Revision ID: c8e3a5b7d9f2
Revises: b7d2f4a6c8e1
Create Date: 2026-12-26 00:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c8e3a5b7d9f2'
down_revision = 'b7d2f4a6c8e1'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('transaction', sa.Column('notified_confirmations', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('transaction', 'notified_confirmations')
