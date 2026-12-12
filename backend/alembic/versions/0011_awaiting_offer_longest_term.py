"""awaiting offer longest term

An awaiting offer holds the longest term its lender allows, so the offer saved from it keeps
that term open. A row stored without one holds null: an offer of a fixed term.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE awaiting_offers SET data = data || '{\"max_term_months\": null}'::jsonb "
        "WHERE NOT data ? 'max_term_months'"
    )


def downgrade() -> None:
    op.execute("UPDATE awaiting_offers SET data = data - 'max_term_months'")
