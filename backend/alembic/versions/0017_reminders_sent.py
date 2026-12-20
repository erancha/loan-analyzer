"""reminders sent

The day the agent last emailed its admins each kind of reminder, so a restart on a reminder day
sends none twice and a day the agent was down on is made up.

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reminders_sent",
        sa.Column("kind", sa.Text(), primary_key=True),
        sa.Column("sent_on", sa.Date(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("reminders_sent")
