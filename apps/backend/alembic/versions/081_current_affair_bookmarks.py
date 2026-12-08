"""081_current_affair_bookmarks

Revision ID: 081_current_affair_bookmarks
Revises: 080_free_trial_days
Create Date: 2026-12-08 00:00:00.000000

Students can save current affairs articles; they are listed under Bookmarks > Current Affairs.
(The app also creates this table on startup if it is missing.)
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "081_current_affair_bookmarks"
down_revision: Union[str, None] = "080_free_trial_days"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ensure_current_affairs_pk(bind) -> None:
    """The bookmark FK needs current_affairs.id to be a key. A database restored from a dump
    without its constraints can lack the primary key and hold repeated copies of a row.
    Byte-identical copies are dropped (nothing is lost); rows that share an id but differ stop
    the migration, so nobody's data is deleted by guesswork."""
    if sa.inspect(bind).get_pk_constraint("current_affairs").get("constrained_columns"):
        return
    conflicting = bind.execute(sa.text(
        "SELECT id FROM current_affairs GROUP BY id "
        "HAVING count(DISTINCT (title, content, topic, subtopic, date, is_published, created_by_id, created_at, updated_at)) > 1"
    )).fetchall()
    if conflicting:
        raise RuntimeError(
            "current_affairs has no primary key and these ids are used by different rows: "
            f"{[r[0] for r in conflicting]}. Give them distinct ids, then rerun the migration."
        )
    bind.execute(sa.text(
        "DELETE FROM current_affairs a USING current_affairs b WHERE a.id = b.id AND a.ctid > b.ctid"
    ))
    op.create_primary_key("current_affairs_pkey", "current_affairs", ["id"])
    # New articles must not reuse an existing id
    bind.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('current_affairs', 'id'), "
        "(SELECT COALESCE(max(id), 1) FROM current_affairs)) "
        "WHERE pg_get_serial_sequence('current_affairs', 'id') IS NOT NULL"
    ))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "current_affair_bookmarks" in inspector.get_table_names():
        return
    _ensure_current_affairs_pk(bind)
    op.create_table(
        "current_affair_bookmarks",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("current_affair_id", sa.BigInteger(), sa.ForeignKey("current_affairs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "current_affair_id", name="uq_current_affair_bookmark"),
    )
    op.create_index("ix_current_affair_bookmarks_user_id", "current_affair_bookmarks", ["user_id"])
    op.create_index("ix_current_affair_bookmarks_current_affair_id", "current_affair_bookmarks", ["current_affair_id"])


def downgrade() -> None:
    op.drop_index("ix_current_affair_bookmarks_current_affair_id", table_name="current_affair_bookmarks")
    op.drop_index("ix_current_affair_bookmarks_user_id", table_name="current_affair_bookmarks")
    op.drop_table("current_affair_bookmarks")
