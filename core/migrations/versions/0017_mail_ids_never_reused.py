"""mail_messages: AUTOINCREMENT, so a message id is never reused

Revision ID: 0017
Revises: 0016

Links and tags refer to a cached message as `mail:<id>`. Without AUTOINCREMENT SQLite reuses ids after the cache is
emptied (new account, server renumbered the mailbox, KEEP limit), so an old link could point at another message.
The table is rebuilt (SQLite cannot change this in place); existing rows keep their ids and the sequence starts above them.
"""
from alembic import op

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('mail_messages', recreate='always', table_kwargs={'sqlite_autoincrement': True}):
        pass


def downgrade() -> None:
    with op.batch_alter_table('mail_messages', recreate='always', table_kwargs={'sqlite_autoincrement': False}):
        pass
