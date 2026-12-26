"""plan payment ceiling

The most a person accepts to pay a month is one figure, a payment ceiling, on a loan's check and
on a mortgage plan alike, so the plan's column takes that name, and so does the figure in each
stored mortgage.planned event, which the page reads.

Revision ID: 0021
Revises: 0020
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    op.alter_column("mortgage_plans", old, new_column_name=new)
    op.execute(
        f"""
        UPDATE check_events
        SET data = (data - '{old}') || jsonb_build_object('{new}', data -> '{old}')
        WHERE type = 'mortgage.planned' AND data ? '{old}'
        """
    )


def upgrade() -> None:
    _rename("payment_limit", "payment_ceiling")


def downgrade() -> None:
    _rename("payment_ceiling", "payment_limit")
