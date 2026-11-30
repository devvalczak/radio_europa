"""calendar: repeating events (rule, zone, excluded occurrences, last reminded occurrence)

Revision ID: 0018
Revises: 0017
"""
import sqlalchemy as sa
from alembic import op


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('calendar_events', schema=None) as batch_op:
        batch_op.add_column(sa.Column('repeat', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('repeat_tz', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('exdates', sa.Text(), server_default='', nullable=False))
        batch_op.add_column(sa.Column('reminded_for', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('calendar_events', schema=None) as batch_op:
        batch_op.drop_column('reminded_for')
        batch_op.drop_column('exdates')
        batch_op.drop_column('repeat_tz')
        batch_op.drop_column('repeat')
