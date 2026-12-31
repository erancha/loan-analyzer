"""taken loans

A check's person reports which offer they took. taken_loans holds that loan, one row per check:
the offer it was taken on, the loan as its lender approved it with its figures and the balance
after each payment, and the day it started, null until the person confirms the report.

Revision ID: 0023
Revises: 0022
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "taken_loans",
        sa.Column(
            "check_id",
            sa.Text(),
            sa.ForeignKey("checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("offer_id", sa.Text(), nullable=False),
        sa.Column("started_on", sa.Date()),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("taken_loans")
