"""Activity log of everything done to an uploaded paper (see app/services/exam_activity_service.py).

One append-only row per event: upload, extraction, translation, question review, publishing, vectors,
similar-question lists, deletion. Rows are never updated or deleted, and outlive their exam: `exam_id` is
a plain column (no foreign key) and `exam_label` keeps the paper's name, so the history of a deleted or
overwritten paper stays readable.
"""
from datetime import datetime, timezone
from typing import Any, Optional

from sqlmodel import Field, Index, SQLModel

from app.db.models.types import BigIntPK, DateTimeTZ, PortableJSON


class ExamActivityLog(SQLModel, table=True):
    __tablename__ = "exam_activity_logs"
    __table_args__ = (Index("ix_exam_activity_logs_exam_created", "exam_id", "created_at"),)

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    exam_id: Optional[int] = Field(default=None, index=True, sa_type=BigIntPK)
    exam_label: Optional[str] = Field(default=None, max_length=300)
    # upload | extraction | translation | review | publish | vectors | similar | delete
    stage: str = Field(max_length=32, index=True)
    action: str = Field(max_length=64, index=True)
    # started | success | warning | failed | info
    status: str = Field(default="info", max_length=16)
    message: str = Field(default="")
    details: Optional[Any] = Field(default=None, sa_type=PortableJSON)
    actor_id: Optional[int] = Field(default=None, index=True, sa_type=BigIntPK)
    actor_email: Optional[str] = Field(default=None, max_length=255)
    actor_name: Optional[str] = Field(default=None, max_length=255)
    # admin (a person did it) | system (automatic: worker, nightly job) | script (command line)
    source: str = Field(default="system", max_length=16)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), sa_type=DateTimeTZ, index=True
    )
