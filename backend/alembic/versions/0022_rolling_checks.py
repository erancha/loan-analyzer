"""rolling checks

A rolling check, one purchase financed by a regular loan and a balloon, is a kind of its own.
rolling_checks takes its plan's four amounts, its goal and the payment ceiling on the two loans
together, with the ceiling's source. rolling_recommendations takes its one recommendation, which
names an option of each loan.

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rolling_checks",
        sa.Column(
            "check_id",
            sa.Text(),
            sa.ForeignKey("checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("price", sa.Numeric(), nullable=False),
        sa.Column("own_capital", sa.Numeric(), nullable=False),
        sa.Column("sale_price", sa.Numeric(), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.Text()),
        sa.Column("payment_ceiling", sa.Numeric()),
        sa.Column("ceiling_source", sa.Text()),
    )
    op.create_table(
        "rolling_recommendations",
        sa.Column("check_id", sa.Text(), sa.ForeignKey("checks.id"), primary_key=True),
        sa.Column("data", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("rolling_recommendations")
    op.drop_table("rolling_checks")
