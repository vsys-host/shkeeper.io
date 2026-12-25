"""Add confirmations to transaction

Revision ID: b7d2f4a6c8e1
Revises: e4f8a9b2c1d8
Create Date: 2026-12-26 00:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7d2f4a6c8e1'
down_revision = 'e4f8a9b2c1d8'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('transaction', sa.Column('confirmations', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('transaction', 'confirmations')
