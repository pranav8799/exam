"""085_two_plan_model

Revision ID: 085_two_plan_model
Revises: 087_translation_runs_and_app_logs
Create Date: 2026-12-18 00:00:00.000000

Two paid plans, each billed monthly or yearly (client, 18 Dec 2026):
  Plan 1: ₹199/month, ₹1,799/year: unlimited PYQ Simulation and Analyse & Practice, analytics, study planner,
          challenges.
  Plan 2: ₹299/month, ₹2,499/year: everything in Plan 1, plus current affairs.
A plan's level is metadata_json.level (see app.services.free_plan). Other paid plans are deactivated so they
leave the pricing page; subscriptions already running on them keep working until they end, with every feature
(plans without a level count as Plan 2). Idempotent: an existing plan with one of these codes is updated.
"""
import json
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "085_two_plan_model"
down_revision: Union[str, None] = "087_translation_runs_and_app_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# code, name, price in paise, billing interval, level, display order
PLANS = [
    ("PLAN1_MONTHLY", "Plan 1", 19900, "MONTHLY", 1, 10),
    ("PLAN2_MONTHLY", "Plan 2", 29900, "MONTHLY", 2, 11),
    ("PLAN1_YEARLY", "Plan 1", 179900, "YEARLY", 1, 20),
    ("PLAN2_YEARLY", "Plan 2", 249900, "YEARLY", 2, 21),
]
DESCRIPTIONS = {
    1: "PYQ Simulation, Analyse & Practice PYQs, Study Planner, Challenges and Analytics.",
    2: "Everything in Plan 1, plus Current Affairs.",
}


def upgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    meta_sql = "CAST(:meta AS JSONB)" if pg else ":meta"
    now = datetime.now(timezone.utc)
    codes = [p[0] for p in PLANS]

    # Older paid plans leave the pricing page (soft flag; running subscriptions are untouched)
    bind.execute(
        sa.text("UPDATE subscription_plans SET is_active = :f WHERE price_cents > 0 AND plan_code NOT IN :codes")
        .bindparams(sa.bindparam("codes", expanding=True)),
        {"f": False, "codes": codes},
    )

    for code, name, price, interval, level, order in PLANS:
        params = {
            "code": code, "name": name, "desc": DESCRIPTIONS[level], "price": price, "order": order,
            "meta": json.dumps({"level": level}), "t": True, "now": now,
        }
        exists = bind.execute(sa.text("SELECT id FROM subscription_plans WHERE plan_code = :code"), {"code": code}).first()
        # The interval is a Postgres enum: the literal is cast by the database (a bound text parameter isn't)
        if exists:
            bind.execute(sa.text(
                f"UPDATE subscription_plans SET name = :name, description = :desc, price_cents = :price, "
                f"currency = 'INR', billing_interval = '{interval}', display_order = :order, is_active = :t, "
                f"metadata_json = {meta_sql} WHERE plan_code = :code"
            ), params)
        else:
            bind.execute(sa.text(
                "INSERT INTO subscription_plans (plan_code, name, description, price_cents, currency, billing_interval, "
                f"display_order, is_active, metadata_json, created_at) VALUES (:code, :name, :desc, :price, 'INR', "
                f"'{interval}', :order, :t, {meta_sql}, :now)"
            ), params)


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE subscription_plans SET is_active = :f WHERE plan_code IN :codes")
        .bindparams(sa.bindparam("codes", expanding=True)),
        {"f": False, "codes": [p[0] for p in PLANS]},
    )
