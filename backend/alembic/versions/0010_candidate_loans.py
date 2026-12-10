"""candidate loans

The table of the loans a check weighs, each a real offer or an example, is named for what a row
is; the code keeps calling a row an Option.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

# Each pair: the old name and the new one.
_NAMES = (
    ("options", "candidate_loans"),
    ("options_pkey", "candidate_loans_pkey"),
    ("options_check_id_fkey", "candidate_loans_check_id_fkey"),
    ("ix_options_check_id", "ix_candidate_loans_check_id"),
)


def _rename(names: tuple[tuple[str, str], ...]) -> None:
    (old_table, new_table), (old_pkey, new_pkey), (old_fkey, new_fkey), (old_ix, new_ix) = names
    op.rename_table(old_table, new_table)
    op.execute(f"ALTER TABLE {new_table} RENAME CONSTRAINT {old_pkey} TO {new_pkey}")
    op.execute(f"ALTER TABLE {new_table} RENAME CONSTRAINT {old_fkey} TO {new_fkey}")
    op.execute(f"ALTER INDEX {old_ix} RENAME TO {new_ix}")


def upgrade() -> None:
    _rename(_NAMES)


def downgrade() -> None:
    _rename(tuple((new, old) for old, new in _NAMES))
