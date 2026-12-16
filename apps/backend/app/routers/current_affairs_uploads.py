"""Admin: upload a Prelims Facts / Mains Analysis / One-liners PDF, check its items' dates, publish.

    POST   /current-affairs/uploads                     file + kind + default_date -> items saved as drafts
    GET    /current-affairs/uploads                     past uploads, newest first
    GET    /current-affairs/uploads/{id}                one upload with its items
    PATCH  /current-affairs/uploads/{id}/items          change items' dates; remove items
    POST   /current-affairs/uploads/{id}/publish        students can see its items
    POST   /current-affairs/uploads/{id}/unpublish      back to draft
    DELETE /current-affairs/uploads/{id}                the upload and all its items

Every item gets the upload's default date; the review screen changes single items' dates (e.g. a
PDF that runs from 29 Sep to 3 Oct). Items are drafts (is_published = False) until published.
This router is included before the main current-affairs router so that GET /current-affairs/uploads
is not taken for GET /current-affairs/{id}.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlmodel import asc, col, delete, desc, func, select

from app.core.deps import require_admin_section
from app.current_affairs_import import KIND_LABELS, ParseError, parse_pdf
from app.db.models.current_affairs import PDF_KINDS, CurrentAffair, CurrentAffairBookmark, CurrentAffairUpload
from app.db.models.user import User
from app.db.session import AsyncSession, get_async_session

router = APIRouter(prefix="/current-affairs/uploads", tags=["Current Affairs — PDF uploads"])
admin_only = require_admin_section("admin.current_affairs")

MAX_PDF_BYTES = 25 * 1024 * 1024


class UploadItem(BaseModel):
    id: int
    position: Optional[int]
    date: dt.date
    title: str
    gs_paper: Optional[str]
    subject: Optional[str]
    microtheme: Optional[str]
    nano_theme: Optional[str]
    source: Optional[str]
    is_published: bool
    content: str
    data: Optional[Dict[str, Any]]
    created_at: datetime  # extracted from the PDF
    updated_at: datetime  # last change (date moved, published, ...)
    published_at: Optional[datetime]


class UploadSummary(BaseModel):
    id: int
    kind: str
    kind_label: str
    filename: str
    default_date: dt.date
    pdf_month: Optional[str]
    status: str
    item_count: int
    warnings: List[str]
    created_at: datetime  # uploaded
    extracted_at: Optional[datetime]
    published_at: Optional[datetime]
    uploaded_by: Optional[str] = None
    # date -> number of items on it, so the list shows how the upload is spread
    dates: Dict[str, int] = {}


class UploadDetail(UploadSummary):
    items: List[UploadItem]


class ItemDateChange(BaseModel):
    id: int
    date: dt.date


class ItemsPatch(BaseModel):
    dates: List[ItemDateChange] = []
    remove_ids: List[int] = []


def _summary(up: CurrentAffairUpload, dates: Dict[str, int], uploaded_by: Optional[str] = None) -> UploadSummary:
    return UploadSummary(
        id=up.id, kind=up.kind, kind_label=KIND_LABELS.get(up.kind, up.kind), filename=up.filename,
        default_date=up.default_date, pdf_month=up.pdf_month, status=up.status, item_count=up.item_count,
        warnings=list(up.warnings or []), created_at=up.created_at, extracted_at=up.extracted_at,
        published_at=up.published_at, uploaded_by=uploaded_by, dates=dates,
    )


async def _user_names(session: AsyncSession, ids: set) -> Dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    rows = (await session.exec(select(User.id, User.full_name).where(col(User.id).in_(ids)))).all()
    return {i: n for i, n in rows}


def _item(a: CurrentAffair) -> UploadItem:
    return UploadItem(
        id=a.id, position=a.position, date=a.date, title=a.title, gs_paper=a.gs_paper, subject=a.topic,
        microtheme=a.subtopic, nano_theme=a.nano_theme, source=a.source, is_published=a.is_published,
        content=a.content, data=a.data, created_at=a.created_at, updated_at=a.updated_at, published_at=a.published_at,
    )


async def _items(session: AsyncSession, upload_id: int) -> List[CurrentAffair]:
    stmt = select(CurrentAffair).where(CurrentAffair.upload_id == upload_id).order_by(asc(func.coalesce(CurrentAffair.position, 0)), asc(CurrentAffair.id))
    return list((await session.exec(stmt)).all())


async def _detail(session: AsyncSession, up: CurrentAffairUpload) -> UploadDetail:
    items = await _items(session, up.id)
    dates: Dict[str, int] = {}
    for a in items:
        dates[a.date.isoformat()] = dates.get(a.date.isoformat(), 0) + 1
    names = await _user_names(session, {up.uploaded_by_id})
    return UploadDetail(**_summary(up, dates, names.get(up.uploaded_by_id)).model_dump(), items=[_item(a) for a in items])


async def _get_upload(session: AsyncSession, upload_id: int) -> CurrentAffairUpload:
    up = await session.get(CurrentAffairUpload, upload_id)
    if not up:
        raise HTTPException(status_code=404, detail="Upload not found")
    return up


@router.post("", response_model=UploadDetail)
async def upload_current_affairs_pdf(
    file: UploadFile = File(...),
    kind: str = Form(..., description="prelims, mains or one_liner"),
    default_date: dt.date = Form(..., description="Date every item gets at first (YYYY-MM-DD)"),
    allow_duplicate: bool = Form(False, description="Upload even if this exact file was uploaded before"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    if kind not in PDF_KINDS:
        raise HTTPException(status_code=400, detail=f"kind must be one of: {', '.join(PDF_KINDS)}")
    received_at = datetime.now(timezone.utc)
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="The PDF is larger than 25 MB.")
    if not pdf_bytes.lstrip()[:5] == b"%PDF-":
        raise HTTPException(status_code=400, detail="This file is not a PDF.")
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    if not allow_duplicate:
        dup = (await session.exec(select(CurrentAffairUpload).where(CurrentAffairUpload.file_sha256 == sha))).first()
        if dup:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"This exact file was already uploaded on {dup.created_at:%d %b %Y} ({dup.item_count} items, {dup.status}).",
                    "upload_id": dup.id,
                },
            )
    try:
        result = await asyncio.to_thread(parse_pdf, kind, pdf_bytes)
    except ParseError as e:
        raise HTTPException(status_code=422, detail=str(e))

    up = CurrentAffairUpload(
        kind=kind, filename=(file.filename or "upload.pdf")[:255], file_sha256=sha, default_date=default_date,
        pdf_month=result.month, status="draft", item_count=len(result.items), warnings=list(result.warnings),
        uploaded_by_id=current_user.id, created_at=received_at, extracted_at=datetime.now(timezone.utc),
    )
    if result.month and result.month != default_date.strftime("%Y-%m"):
        up.warnings = [f"The PDF is titled \"{result.doc_title}\" but the default date is {default_date:%d %b %Y}; check the dates before publishing."] + up.warnings
    session.add(up)
    await session.flush()
    now = up.extracted_at
    for pos, it in enumerate(result.items, start=1):
        session.add(CurrentAffair(
            title=it["title"], content=it["content"], topic=it.get("subject"), subtopic=it.get("microtheme"),
            nano_theme=it.get("nano_theme"), gs_paper=it.get("gs_paper"), source=(it.get("source") or None) and it["source"][:500],
            data=it.get("data"), kind=kind, date=default_date, is_published=False, upload_id=up.id, position=pos,
            created_by_id=current_user.id, created_at=now, updated_at=now,
        ))
    await session.commit()
    await session.refresh(up)
    return await _detail(session, up)


@router.get("", response_model=List[UploadSummary])
async def list_current_affairs_uploads(
    kind: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    stmt = select(CurrentAffairUpload).order_by(desc(CurrentAffairUpload.created_at), desc(CurrentAffairUpload.id))
    if kind:
        stmt = stmt.where(CurrentAffairUpload.kind == kind)
    uploads = list((await session.exec(stmt)).all())
    dates: Dict[int, Dict[str, int]] = {u.id: {} for u in uploads}
    if uploads:
        rows = (await session.exec(
            select(CurrentAffair.upload_id, CurrentAffair.date, func.count())
            .where(col(CurrentAffair.upload_id).in_(list(dates)))
            .group_by(CurrentAffair.upload_id, CurrentAffair.date)
        )).all()
        for uid, d, n in rows:
            dates[uid][d.isoformat() if hasattr(d, "isoformat") else str(d)] = n
    names = await _user_names(session, {u.uploaded_by_id for u in uploads})
    return [_summary(u, dict(sorted(dates[u.id].items())), names.get(u.uploaded_by_id)) for u in uploads]


@router.get("/{upload_id}", response_model=UploadDetail)
async def get_current_affairs_upload(
    upload_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    return await _detail(session, await _get_upload(session, upload_id))


@router.patch("/{upload_id}/items", response_model=UploadDetail)
async def update_current_affairs_upload_items(
    upload_id: int,
    body: ItemsPatch,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    up = await _get_upload(session, upload_id)
    items = {a.id: a for a in await _items(session, upload_id)}
    unknown = [c.id for c in body.dates if c.id not in items] + [i for i in body.remove_ids if i not in items]
    if unknown:
        raise HTTPException(status_code=400, detail=f"These items are not part of this upload: {sorted(set(unknown))}")
    now = datetime.now(timezone.utc)
    for change in body.dates:
        a = items[change.id]
        if a.date != change.date:
            a.date = change.date
            a.updated_at = now
            session.add(a)
    if body.remove_ids:
        await session.exec(delete(CurrentAffairBookmark).where(col(CurrentAffairBookmark.current_affair_id).in_(body.remove_ids)))
        await session.exec(delete(CurrentAffair).where(col(CurrentAffair.id).in_(body.remove_ids)))
        up.item_count = len(items) - len(set(body.remove_ids))
        session.add(up)
    await session.commit()
    await session.refresh(up)
    return await _detail(session, up)


async def _set_published(session: AsyncSession, up: CurrentAffairUpload, published: bool) -> UploadDetail:
    now = datetime.now(timezone.utc)
    for a in await _items(session, up.id):
        a.is_published = published
        a.published_at = now if published else None
        a.updated_at = now
        session.add(a)
    up.status = "published" if published else "draft"
    up.published_at = now if published else None
    session.add(up)
    await session.commit()
    await session.refresh(up)
    return await _detail(session, up)


@router.post("/{upload_id}/publish", response_model=UploadDetail)
async def publish_current_affairs_upload(
    upload_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    up = await _get_upload(session, upload_id)
    if up.item_count == 0:
        raise HTTPException(status_code=400, detail="This upload has no items left to publish.")
    return await _set_published(session, up, True)


@router.post("/{upload_id}/unpublish", response_model=UploadDetail)
async def unpublish_current_affairs_upload(
    upload_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    return await _set_published(session, await _get_upload(session, upload_id), False)


@router.delete("/{upload_id}", response_model=dict)
async def delete_current_affairs_upload(
    upload_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(admin_only),
):
    up = await _get_upload(session, upload_id)
    item_ids = [a.id for a in await _items(session, upload_id)]
    if item_ids:
        await session.exec(delete(CurrentAffairBookmark).where(col(CurrentAffairBookmark.current_affair_id).in_(item_ids)))
        await session.exec(delete(CurrentAffair).where(col(CurrentAffair.id).in_(item_ids)))
    await session.delete(up)
    await session.commit()
    return {"status": "deleted", "items_deleted": len(item_ids)}
