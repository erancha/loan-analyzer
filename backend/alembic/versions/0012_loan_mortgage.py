"""loan mortgage

A check's loan says whether it is a track of a mortgage, in the check's row and in the event
that tells the page of the loan. A loan stored without the mark is a consumer loan.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE checks SET loan = loan || '{\"mortgage\": false}'::jsonb "
        "WHERE jsonb_typeof(loan) = 'object' AND NOT loan ? 'mortgage'"
    )
    op.execute(
        "UPDATE check_events SET data = data || '{\"mortgage\": false}'::jsonb "
        "WHERE type = 'loan.set' AND NOT data ? 'mortgage'"
    )


def downgrade() -> None:
    op.execute("UPDATE checks SET loan = loan - 'mortgage' WHERE jsonb_typeof(loan) = 'object'")
    op.execute("UPDATE check_events SET data = data - 'mortgage' WHERE type = 'loan.set'")
