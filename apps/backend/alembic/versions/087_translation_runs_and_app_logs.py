"""087_translation_runs_and_app_logs

Revision ID: 087_translation_runs_and_app_logs
Revises: 086_exam_activity_logs
Create Date: 2026-12-21 00:00:00.000000

translation_runs: the translation runs an admin starts from Admin -> Translations (estimate, progress,
spend, Stop button), now that nothing translates automatically. app_logs: the central log behind
Admin -> Logs (warnings, errors and key events from every service, kept 30 days). Idempotent: the app
runs the same SQL on startup (app/db/session.py). Also seeds the `admin.logs` section permission so custom
roles can be given the Logs page.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.ops_schema import OPS_TABLES_SQL

revision: str = "087_translation_runs_and_app_logs"
down_revision: Union[str, None] = "086_exam_activity_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PERMISSION = ("admin.logs", "Logs", "See every warning, error and key event from all services, papers and AI requests.")


def upgrade() -> None:
    for stmt in OPS_TABLES_SQL:
        op.execute(stmt)

    bind = op.get_bind()
    if "permissions" in sa.inspect(bind).get_table_names():
        permissions = sa.table(
            "permissions",
            sa.column("key", sa.String),
            sa.column("label", sa.String),
            sa.column("description", sa.String),
            sa.column("created_at", sa.DateTime(timezone=True)),
        )
        existing = {row[0] for row in bind.execute(sa.select(permissions.c.key))}
        key, label, description = PERMISSION
        if key not in existing:
            bind.execute(
                permissions.insert().values(key=key, label=label, description=description, created_at=sa.func.now())
            )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM permissions WHERE key = :key").bindparams(key=PERMISSION[0]))
    op.execute("DROP TABLE IF EXISTS app_logs")
    op.execute("DROP TABLE IF EXISTS translation_runs")
