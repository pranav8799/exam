"""084_current_affairs_timestamps

Revision ID: 084_current_affairs_timestamps
Revises: 083_current_affairs_pdf_import
Create Date: 2026-12-16 00:00:00.000000

When a current-affairs PDF was extracted (current_affair_uploads.extracted_at) and when each item
was published (current_affairs.published_at), shown to admins on the uploads screen and to
students on each item. Existing rows are filled from what is known. Idempotent: the app runs the
same statements on startup (app/db/current_affairs_schema.py).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "084_current_affairs_timestamps"
down_revision: Union[str, None] = "083_current_affairs_pdf_import"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE = [
    "ALTER TABLE current_affair_uploads ADD COLUMN IF NOT EXISTS extracted_at TIMESTAMPTZ",
    "ALTER TABLE current_affairs ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ",
    "UPDATE current_affair_uploads SET extracted_at = created_at WHERE extracted_at IS NULL",
    """UPDATE current_affairs ca SET published_at = COALESCE(u.published_at, ca.created_at)
       FROM current_affair_uploads u
       WHERE ca.upload_id = u.id AND ca.is_published AND ca.published_at IS NULL""",
    """UPDATE current_affairs SET published_at = created_at
       WHERE upload_id IS NULL AND is_published AND published_at IS NULL""",
]


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("ALTER TABLE current_affairs DROP COLUMN IF EXISTS published_at")
    op.execute("ALTER TABLE current_affair_uploads DROP COLUMN IF EXISTS extracted_at")
