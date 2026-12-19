"""086_exam_activity_logs

Revision ID: 086_exam_activity_logs
Revises: 084_current_affairs_timestamps
Create Date: 2026-12-20 00:00:00.000000

Activity log of uploaded papers (Admin → Upload & Exam Pipeline): one append-only row per event a paper
goes through (upload, extraction, translation, question review, publish, vectors, similar lists, deletion),
with the time, the person or job that did it and the details. `exam_id` has no foreign key on purpose, so a
deleted paper's history stays. Idempotent: the app runs the same SQL on startup (app/db/session.py).
"""
from typing import Sequence, Union

from alembic import op

from app.db.exam_activity_schema import EXAM_ACTIVITY_LOG_SQL

revision: str = "086_exam_activity_logs"
down_revision: Union[str, None] = "084_current_affairs_timestamps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for stmt in EXAM_ACTIVITY_LOG_SQL:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS exam_activity_logs")
