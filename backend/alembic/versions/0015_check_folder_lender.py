"""check folder lender

A mortgage folder names the one bank its tracks come from, once a loaded track names it; the
checks list titles the folder by it. Every folder stored before names none.

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("checks", sa.Column("folder_lender", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("checks", "folder_lender")
