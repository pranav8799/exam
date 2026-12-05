"""080_free_trial_days

Revision ID: 080_free_trial_days
Revises: 079_payment_orders
Create Date: 2026-12-04 00:00:00.000000

New students get every Pro feature for a number of days after signing up. Admins set the number
in the dashboard (site_settings.free_trial_days, 0 = no trial).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "080_free_trial_days"
down_revision: Union[str, None] = "079_payment_orders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_DAYS = 7


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "site_settings" not in inspector.get_table_names():
        return  # created on first use by SiteSettingsService, with this column
    columns = {c["name"] for c in inspector.get_columns("site_settings")}
    if "free_trial_days" not in columns:
        op.add_column(
            "site_settings",
            sa.Column("free_trial_days", sa.Integer(), nullable=False, server_default=sa.text(str(DEFAULT_DAYS))),
        )


def downgrade() -> None:
    op.drop_column("site_settings", "free_trial_days")
