"""remember a channel deleted by hand

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
import app.db.models


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('operation_channel', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lost_at', app.db.models.UtcDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('operation_channel', schema=None) as batch_op:
        batch_op.drop_column('lost_at')
