"""check folder

A check may be a mortgage folder: it stands for the person's whole mortgage, holds no loan, and
the tracks pasted into its chat open as checks of their own. Every check stored before is not
one.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "checks",
        sa.Column("folder", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("checks", "folder")
