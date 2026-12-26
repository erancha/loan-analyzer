"""person finances

A person's monthly finances, net fixed income and fixed expenses, become one row per person in
person_finances, where every check stored its own pair. Each person takes the figures of their
latest check that told both, or else of their latest check that told one; the checks' column is
dropped.

Revision ID: 0019
Revises: 0018
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "person_finances",
        sa.Column("user_id", sa.Text(), primary_key=True),
        sa.Column("net_fixed_income", sa.Numeric()),
        sa.Column("fixed_expenses", sa.Numeric()),
    )
    op.execute(
        """
        INSERT INTO person_finances (user_id, net_fixed_income, fixed_expenses)
        SELECT DISTINCT ON (user_id)
               user_id,
               (finances ->> 'net_fixed_income')::numeric,
               (finances ->> 'fixed_expenses')::numeric
        FROM checks
        WHERE finances ->> 'net_fixed_income' IS NOT NULL
           OR finances ->> 'fixed_expenses' IS NOT NULL
        ORDER BY user_id,
                 (finances ->> 'net_fixed_income' IS NOT NULL
                  AND finances ->> 'fixed_expenses' IS NOT NULL) DESC,
                 created_at DESC
        """
    )
    op.drop_column("checks", "finances")


def downgrade() -> None:
    op.add_column(
        "checks",
        sa.Column("finances", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.execute(
        """
        UPDATE checks
        SET finances = jsonb_build_object(
            'net_fixed_income', person.net_fixed_income::text,
            'fixed_expenses', person.fixed_expenses::text)
        FROM person_finances AS person
        WHERE person.user_id = checks.user_id
        """
    )
    op.drop_table("person_finances")
