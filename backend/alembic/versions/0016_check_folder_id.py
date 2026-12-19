"""check folder id

A check made for a track loaded in a mortgage folder names that folder, so the checks list nests
it under the folder and the folder is archived and restored with it. The checks of tracks loaded
before take the folder their track.loaded event names.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("checks", sa.Column("folder_id", sa.Text(), nullable=True))
    op.create_index("ix_checks_folder_id", "checks", ["folder_id"])
    op.execute(
        """
        UPDATE checks SET folder_id = loaded.data->>'source_check_id'
        FROM check_events loaded, checks folder
        WHERE loaded.check_id = checks.id
          AND loaded.type = 'track.loaded'
          AND folder.id = loaded.data->>'source_check_id'
          AND folder.folder
          AND folder.user_id = checks.user_id
        """
    )


def downgrade() -> None:
    op.drop_index("ix_checks_folder_id", table_name="checks")
    op.drop_column("checks", "folder_id")
