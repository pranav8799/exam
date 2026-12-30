from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case
from sqlmodel import select, desc, func, asc, col
from app.db.session import AsyncSession, get_async_session
from app.core.deps import require_current_affairs, require_roles, require_admin_section
from app.db.models.enums import UserRole
from app.db.models.user import User
from app.db.models.current_affairs import ALL_KINDS, KIND_NEWS, KIND_ONE_LINER, CurrentAffair, CurrentAffairBookmark
from app.services.current_affairs_pyq_service import find_tagged_pyqs
from pydantic import BaseModel, ConfigDict
import datetime as dt
from datetime import datetime, timezone

# In the app: Plan 2 students and staff only (see require_current_affairs).
router = APIRouter(prefix="/current-affairs", tags=["Current Affairs"])
# Unauthenticated, read-only feed for the public marketing site (SEO pages): headlines only, no article text.
public_router = APIRouter(prefix="/public/current-affairs", tags=["Public — Current Affairs"])

class CurrentAffairCreate(BaseModel):
    title: str
    content: str
    topic: Optional[str] = None
    subtopic: Optional[str] = None
    date: Optional[dt.date] = None

class CurrentAffairRead(BaseModel):
    id: int
    title: str
    content: str
    topic: Optional[str]
    subtopic: Optional[str]
    date: dt.date
    created_at: datetime
    updated_at: datetime
    is_published: bool
    # news | prelims | mains | one_liner. PDF items: topic = Subject, subtopic = Microtheme.
    kind: str = KIND_NEWS
    gs_paper: Optional[str] = None
    nano_theme: Optional[str] = None
    source: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    position: Optional[int] = None
    upload_id: Optional[int] = None
    published_at: Optional[datetime] = None


class CurrentAffairIndexItem(BaseModel):
    """Light entry for the date picker and archive: no article text."""
    id: int
    kind: str = KIND_NEWS
    date: dt.date
    title: str
    topic: Optional[str]
    subtopic: Optional[str]
    nano_theme: Optional[str] = None


KIND_ALL = "all"  # every section together (the "Current Affairs" tab)
# Within a day: news articles, then Prelims Facts, Mains Analysis and One-liners
_KIND_ORDER = case(*((CurrentAffair.kind == k, i) for i, k in enumerate(ALL_KINDS)), else_=len(ALL_KINDS))


def _kind_filters(kind: str) -> list:
    if kind == KIND_ALL:
        return []
    if kind not in ALL_KINDS:
        raise HTTPException(status_code=400, detail=f"kind must be one of: {', '.join(ALL_KINDS + (KIND_ALL,))}")
    return [CurrentAffair.kind == kind]


def _feed_order() -> tuple:
    return (desc(CurrentAffair.date), _KIND_ORDER, asc(func.coalesce(CurrentAffair.position, 0)), desc(CurrentAffair.id))


def _month_range(month: str) -> tuple[dt.date, dt.date]:
    try:
        start = dt.datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="month must look like 2026-10")
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return start, end

@router.post("/", response_model=CurrentAffairRead)
async def create_current_affair(
    data: CurrentAffairCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.current_affairs"))
):
    affair = CurrentAffair(
        title=data.title,
        content=data.content,
        topic=data.topic,
        subtopic=data.subtopic,
        date=data.date or datetime.now(timezone.utc).date(),
        created_by_id=current_user.id,
        published_at=datetime.now(timezone.utc),  # hand-written articles are published at once
    )
    session.add(affair)
    await session.commit()
    await session.refresh(affair)
    return affair

@router.get("/", response_model=List[CurrentAffairRead])
async def list_current_affairs(
    kind: str = Query(KIND_NEWS, description="news (default), prelims, mains, one_liner, or all"),
    date: Optional[dt.date] = Query(None, description="Only this day (YYYY-MM-DD)"),
    month: Optional[str] = Query(None, description="Only this month (YYYY-MM)"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs)
):
    """Published items of one kind (or all), newest day first; within a day by section, then in the
    order of their PDF."""
    filters = [CurrentAffair.is_published == True, *_kind_filters(kind)]
    if date:
        filters.append(CurrentAffair.date == date)
    if month:
        start, end = _month_range(month)
        filters += [CurrentAffair.date >= start, CurrentAffair.date < end]
    stmt = select(CurrentAffair).where(*filters).order_by(*_feed_order())
    result = await session.exec(stmt)
    return result.all()


@router.get("/index", response_model=List[CurrentAffairIndexItem])
async def current_affairs_index(
    kind: str = Query(..., description="news, prelims, mains, one_liner, or all"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs),
):
    """Every published item of one kind (or all) without its text: which days have items (date
    picker, previous/next day) and the month-wise archive."""
    stmt = (
        select(CurrentAffair.id, CurrentAffair.kind, CurrentAffair.date, CurrentAffair.title, CurrentAffair.topic, CurrentAffair.subtopic, CurrentAffair.nano_theme)
        .where(CurrentAffair.is_published == True, *_kind_filters(kind))
        .order_by(*_feed_order())
    )
    rows = (await session.exec(stmt)).all()
    return [
        CurrentAffairIndexItem(id=i, kind=k, date=d, title=t, topic=tp, subtopic=st, nano_theme=n)
        for i, k, d, t, tp, st, n in rows
    ]

class CurrentAffairBookmarkRead(CurrentAffairRead):
    bookmarked_at: datetime


@router.get("/bookmarks", response_model=List[CurrentAffairBookmarkRead])
async def list_current_affair_bookmarks(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs),
):
    """The signed-in student's saved articles, most recently saved first (unpublished ones are left out)."""
    stmt = (
        select(CurrentAffair, CurrentAffairBookmark.created_at)
        .join(CurrentAffairBookmark, CurrentAffairBookmark.current_affair_id == CurrentAffair.id)
        .where(CurrentAffairBookmark.user_id == current_user.id, CurrentAffair.is_published == True)
        .order_by(desc(CurrentAffairBookmark.created_at))
    )
    rows = (await session.exec(stmt)).all()
    return [
        CurrentAffairBookmarkRead(**CurrentAffairRead.model_validate(a, from_attributes=True).model_dump(), bookmarked_at=saved_at)
        for a, saved_at in rows
    ]


@router.post("/{id}/bookmark", response_model=dict)
async def add_current_affair_bookmark(
    id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs),
):
    affair = await session.get(CurrentAffair, id)
    if not affair or not affair.is_published:
        raise HTTPException(status_code=404, detail="Current affair not found")
    existing = (await session.exec(
        select(CurrentAffairBookmark).where(
            CurrentAffairBookmark.user_id == current_user.id,
            CurrentAffairBookmark.current_affair_id == id,
        )
    )).first()
    if not existing:
        session.add(CurrentAffairBookmark(user_id=current_user.id, current_affair_id=id))
        await session.commit()
    return {"bookmarked": True}


@router.delete("/{id}/bookmark", response_model=dict)
async def remove_current_affair_bookmark(
    id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs),
):
    existing = (await session.exec(
        select(CurrentAffairBookmark).where(
            CurrentAffairBookmark.user_id == current_user.id,
            CurrentAffairBookmark.current_affair_id == id,
        )
    )).first()
    if existing:
        await session.delete(existing)
        await session.commit()
    return {"bookmarked": False}


@router.get("/{id}/pyqs", response_model=dict)
async def current_affair_pyqs(
    id: int,
    language: str = Query("en"),
    limit: int = Query(50, ge=1, le=50),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs),
):
    """PYQs with the same Subject › Microtheme › Nano-Theme as this item (match = "exact"); if there
    are none, those of the same Subject › Microtheme (match = "microtheme"); else none."""
    affair = await session.get(CurrentAffair, id)
    is_staff = current_user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    if not affair or (not affair.is_published and not is_staff):
        raise HTTPException(status_code=404, detail="Current affair not found")
    match, questions = await find_tagged_pyqs(session, affair.topic, affair.subtopic, affair.nano_theme, limit=limit)
    items: list = []
    if questions:
        from app.core.languages import parse_language
        from app.services.question_service import QuestionService

        items = await QuestionService(session)._build_light_recommendation_cards(questions, target_lang=parse_language(language))
    return {
        "match": match,
        "subject": affair.topic,
        "microtheme": affair.subtopic,
        "nano_theme": affair.nano_theme,
        "items": items,
        "total": len(items),
    }


@router.get("/{id}", response_model=CurrentAffairRead)
async def get_current_affair(
    id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_current_affairs)
):
    affair = await session.get(CurrentAffair, id)
    is_staff = current_user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    if not affair or (not affair.is_published and not is_staff):
        raise HTTPException(status_code=404, detail="Current affair not found")
    return affair

@router.put("/{id}", response_model=CurrentAffairRead)
async def update_current_affair(
    id: int,
    data: CurrentAffairCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.current_affairs"))
):
    affair = await session.get(CurrentAffair, id)
    if not affair:
        raise HTTPException(status_code=404, detail="Current affair not found")
    
    affair.title = data.title
    affair.content = data.content
    affair.topic = data.topic
    affair.subtopic = data.subtopic
    if data.date:
        if isinstance(data.date, str):
            affair.date = dt.datetime.strptime(data.date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        else:
            affair.date = data.date
    affair.updated_at = datetime.now(timezone.utc)

    session.add(affair)
    await session.commit()
    await session.refresh(affair)
    return affair

@router.delete("/{id}", response_model=dict)
async def delete_current_affair(
    id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.current_affairs"))
):
    affair = await session.get(CurrentAffair, id)
    if not affair:
        raise HTTPException(status_code=404, detail="Not found")
    await session.delete(affair)
    await session.commit()
    return {"status": "deleted"}


# On the public site: every section with a headline of its own (a one-liner's title is only its question)
_PUBLIC_KINDS = tuple(k for k in ALL_KINDS if k != KIND_ONE_LINER)


class PublicCurrentAffair(BaseModel):
    """A headline for the public site. The article itself is part of Plan 2, so its text is never sent here."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    topic: Optional[str]
    subtopic: Optional[str]
    date: dt.date
    updated_at: datetime


class PublicCurrentAffairPage(BaseModel):
    items: List[PublicCurrentAffair]
    total: int
    page: int
    size: int


@public_router.get("", response_model=PublicCurrentAffairPage)
async def list_public_current_affairs(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=1000),
    topic: Optional[str] = None,
    session: AsyncSession = Depends(get_async_session),
):
    filters = [CurrentAffair.is_published == True, col(CurrentAffair.kind).in_(_PUBLIC_KINDS)]
    if topic:
        filters.append(CurrentAffair.topic == topic)
    total = (await session.exec(select(func.count()).select_from(CurrentAffair).where(*filters))).one()
    stmt = (
        select(CurrentAffair)
        .where(*filters)
        .order_by(*_feed_order())
        .offset((page - 1) * size)
        .limit(size)
    )
    items = (await session.exec(stmt)).all()
    return PublicCurrentAffairPage(items=items, total=total, page=page, size=size)


@public_router.get("/{id}", response_model=PublicCurrentAffair)
async def get_public_current_affair(
    id: int,
    session: AsyncSession = Depends(get_async_session),
):
    affair = await session.get(CurrentAffair, id)
    if not affair or not affair.is_published or affair.kind not in _PUBLIC_KINDS:
        raise HTTPException(status_code=404, detail="Current affair not found")
    return affair
