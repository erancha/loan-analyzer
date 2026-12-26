"""check kinds

What only some kinds of check hold leaves the checks table for a table per kind. loan_checks
takes the loan, the term and the payment ceiling with its source, for every check that holds a
loan or a ceiling. mortgage_folders takes a folder's lender, for every check marked a folder.
A check's kind follows from the rows it has, so the folder mark is dropped, and so is the
folder a track's check named, which mortgage_tracks already records.

A folder's ceiling is a limit on the whole mortgage's payment, so it becomes the payment limit
of the folder's plan where the plan has none; a folder with no plan keeps none. The migration
stops, naming the check, on a folder that holds a loan, on a term with no loan, and on a check
that names a folder while no plan holds its track.

Revision ID: 0020
Revises: 0019
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

# The checks table stored a check with no loan as a JSON null, which is not an SQL null.
_LOAN = "NULLIF(loan, 'null'::jsonb)"

_UNPLACEABLE = {
    "a folder that holds a loan": f"folder AND {_LOAN} IS NOT NULL",
    "a term with no loan": f"{_LOAN} IS NULL AND term_months IS NOT NULL",
    "a track in no plan": (
        "folder_id IS NOT NULL AND id NOT IN (SELECT check_id FROM mortgage_tracks)"
    ),
}


def upgrade() -> None:
    connection = op.get_bind()
    for what, condition in _UNPLACEABLE.items():
        found = (
            connection.execute(sa.text(f"SELECT id FROM checks WHERE {condition} ORDER BY id"))
            .scalars()
            .all()
        )
        if found:
            raise RuntimeError(f"{what}: {', '.join(found)}; settle these checks, then migrate")
    op.create_table(
        "loan_checks",
        sa.Column(
            "check_id",
            sa.Text(),
            sa.ForeignKey("checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("loan", JSONB()),
        sa.Column("term_months", sa.Integer()),
        sa.Column("payment_ceiling", sa.Numeric()),
        sa.Column("ceiling_source", sa.Text()),
    )
    op.create_table(
        "mortgage_folders",
        sa.Column(
            "check_id",
            sa.Text(),
            sa.ForeignKey("checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("lender", sa.Text()),
    )
    op.execute(
        f"""
        INSERT INTO loan_checks (check_id, loan, term_months, payment_ceiling, ceiling_source)
        SELECT id, {_LOAN}, term_months, payment_ceiling, ceiling_source
        FROM checks
        WHERE NOT folder AND ({_LOAN} IS NOT NULL OR payment_ceiling IS NOT NULL)
        """
    )
    op.execute(
        "INSERT INTO mortgage_folders (check_id, lender) "
        "SELECT id, folder_lender FROM checks WHERE folder"
    )
    op.execute(
        """
        UPDATE mortgage_plans SET payment_limit = checks.payment_ceiling
        FROM checks
        WHERE checks.id = mortgage_plans.folder_id AND checks.folder
          AND mortgage_plans.payment_limit IS NULL AND checks.payment_ceiling IS NOT NULL
        """
    )
    op.drop_index("ix_checks_folder_id", table_name="checks")
    for column in (
        "loan",
        "term_months",
        "payment_ceiling",
        "ceiling_source",
        "folder",
        "folder_lender",
        "folder_id",
    ):
        op.drop_column("checks", column)


def downgrade() -> None:
    op.add_column("checks", sa.Column("loan", JSONB()))
    op.add_column("checks", sa.Column("term_months", sa.Integer()))
    op.add_column("checks", sa.Column("payment_ceiling", sa.Numeric()))
    op.add_column("checks", sa.Column("ceiling_source", sa.Text()))
    op.add_column(
        "checks", sa.Column("folder", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("checks", sa.Column("folder_lender", sa.Text()))
    op.add_column("checks", sa.Column("folder_id", sa.Text()))
    op.create_index("ix_checks_folder_id", "checks", ["folder_id"])
    op.execute(
        """
        UPDATE checks
        SET loan = held.loan, term_months = held.term_months,
            payment_ceiling = held.payment_ceiling, ceiling_source = held.ceiling_source
        FROM loan_checks AS held WHERE held.check_id = checks.id
        """
    )
    op.execute(
        """
        UPDATE checks SET folder = true, folder_lender = folder.lender
        FROM mortgage_folders AS folder WHERE folder.check_id = checks.id
        """
    )
    op.execute(
        """
        UPDATE checks SET folder_id = plan.folder_id
        FROM mortgage_tracks AS track
        JOIN mortgage_plans AS plan ON plan.id = track.plan_id
        WHERE track.check_id = checks.id
        """
    )
    op.drop_table("mortgage_folders")
    op.drop_table("loan_checks")
