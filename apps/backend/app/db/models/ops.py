"""Operations tables: past translation runs and the central log (Admin -> Logs).

translation_runs: history only, the paid AI translation was removed. One row per run an admin started, like search_index_runs for vectors: what it
covered (options), what it was expected to cost (estimate), how far it got (progress), how it ended
(summary / error), and the Stop button (stop_requested).

app_logs: warnings, errors and key events from every service (api, worker, worker-translation), written by
app.services.app_log_service. Kept 30 days. Identical messages within a minute are folded into one row
(repeat_count), so a retry storm is one row, not thousands.
"""
from datetime import datetime, timezone
from typing import Any, Optional

from sqlmodel import Field, Index, SQLModel

from app.db.models.types import BigIntPK, DateTimeTZ, PortableJSON


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TranslationRun(SQLModel, table=True):
    __tablename__ = "translation_runs"

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    status: str = Field(max_length=20, index=True)  # queued | running | succeeded | warning | stopped | failed
    trigger: str = Field(default="admin", max_length=20)
    triggered_by_id: Optional[int] = Field(default=None, sa_type=BigIntPK)
    triggered_by_email: Optional[str] = Field(default=None, max_length=255)
    options: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    estimate: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    progress: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    summary: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    error_code: Optional[str] = Field(default=None, max_length=64)
    error_message: Optional[str] = Field(default=None)
    stop_requested: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTimeTZ)
    started_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)
    heartbeat_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)
    finished_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)


class AppLog(SQLModel, table=True):
    __tablename__ = "app_logs"
    __table_args__ = (Index("ix_app_logs_created_level", "created_at", "level"),)

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    created_at: datetime = Field(default_factory=_now, sa_type=DateTimeTZ, index=True)
    last_seen_at: datetime = Field(default_factory=_now, sa_type=DateTimeTZ)
    level: str = Field(max_length=10, index=True)  # INFO (key events only) | WARNING | ERROR | CRITICAL
    service: str = Field(default="local", max_length=64, index=True)  # api | worker | worker-translation | local
    category: str = Field(default="app", max_length=32, index=True)  # translation | extraction | vectors | ...
    logger: str = Field(default="", max_length=128)
    event: Optional[str] = Field(default=None, max_length=64)  # key events: TRANSLATION_RUN_STARTED, ...
    message: str = Field(default="")
    task_id: Optional[str] = Field(default=None, max_length=64)
    exam_id: Optional[int] = Field(default=None, sa_type=BigIntPK, index=True)
    details: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    traceback: Optional[str] = Field(default=None)
    fingerprint: Optional[str] = Field(default=None, max_length=64, index=True)
    repeat_count: int = Field(default=1)
