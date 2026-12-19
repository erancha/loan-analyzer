"""option existing

An option may be the person's existing loan, a track of a mortgage they already hold, rather than
an offer or an example they may take. Every option stored before is one of those.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "candidate_loans",
        sa.Column("existing", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("candidate_loans", "existing")
