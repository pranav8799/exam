from typing import Any, Dict, List, Optional
from datetime import datetime, timezone
import datetime as dt
from sqlalchemy import Column, Index, UniqueConstraint
from sqlmodel import SQLModel, Field
from app.db.models.types import DateTimeTZ, BigIntPK, PortableJSON

# What a current_affairs row is. "news" is the hand-written daily article (the original kind, also
# served to the public marketing site); the other three are extracted from uploaded PDFs.
KIND_NEWS = "news"
KIND_PRELIMS = "prelims"
KIND_MAINS = "mains"
KIND_ONE_LINER = "one_liner"
PDF_KINDS = (KIND_PRELIMS, KIND_MAINS, KIND_ONE_LINER)
ALL_KINDS = (KIND_NEWS,) + PDF_KINDS


class CurrentAffairUpload(SQLModel, table=True):
    """One uploaded Prelims Facts / Mains Analysis / One-liners PDF and the items extracted from it.

    Its items stay unpublished (drafts) until the admin has checked their dates and publishes the upload."""
    __tablename__ = "current_affair_uploads"

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    kind: str = Field(max_length=20, index=True)
    filename: str = Field(max_length=255)
    file_sha256: str = Field(max_length=64, index=True)
    default_date: dt.date
    # Month named in the PDF's title ("October 2026" -> "2026-10"), when it has one
    pdf_month: Optional[str] = Field(default=None, max_length=7)
    status: str = Field(default="draft", max_length=20, index=True)  # draft | published
    item_count: int = Field(default=0)
    warnings: List[str] = Field(default_factory=list, sa_column=Column(PortableJSON, nullable=False))
    uploaded_by_id: Optional[int] = Field(default=None, foreign_key="users.id", ondelete="SET NULL")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), sa_type=DateTimeTZ)  # uploaded
    extracted_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)  # items read from the PDF
    published_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)


class CurrentAffair(SQLModel, table=True):
    __tablename__ = "current_affairs"
    __table_args__ = (Index("ix_current_affairs_kind_date", "kind", "date"),)

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    title: str = Field(max_length=255)
    content: str  # Markdown content (PDF items: generated from `data`; used by bookmarks and the detail page)

    # PDF items: topic = Subject, subtopic = Microtheme, nano_theme = Nano-Theme. These are the PYQ
    # bank's Subject / Topic / Subtopic, which is how "PYQs on this topic" finds matching questions.
    topic: Optional[str] = Field(default=None, index=True)
    subtopic: Optional[str] = Field(default=None, index=True)

    date: dt.date = Field(default_factory=lambda: datetime.now(timezone.utc).date(), index=True)

    is_published: bool = Field(default=True, index=True)

    kind: str = Field(default=KIND_NEWS, max_length=20)
    gs_paper: Optional[str] = Field(default=None, max_length=10)
    nano_theme: Optional[str] = Field(default=None, max_length=255)
    source: Optional[str] = Field(default=None, max_length=500)
    # Structured sections of a PDF item: see app/current_affairs_import
    data: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(PortableJSON, nullable=True))
    upload_id: Optional[int] = Field(default=None, foreign_key="current_affair_uploads.id", ondelete="CASCADE", index=True)
    position: Optional[int] = Field(default=None)  # order within its PDF
    # When students could first see it (set on publish, cleared on unpublish)
    published_at: Optional[datetime] = Field(default=None, sa_type=DateTimeTZ)

    created_by_id: Optional[int] = Field(default=None, foreign_key="users.id", ondelete="SET NULL")

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTimeTZ,
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTimeTZ,
    )


class CurrentAffairBookmark(SQLModel, table=True):
    """A current affairs article a student saved; listed under Bookmarks > Current Affairs."""
    __tablename__ = "current_affair_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "current_affair_id", name="uq_current_affair_bookmark"),)

    id: Optional[int] = Field(default=None, primary_key=True, sa_type=BigIntPK)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    current_affair_id: int = Field(foreign_key="current_affairs.id", ondelete="CASCADE", index=True)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=DateTimeTZ,
    )
