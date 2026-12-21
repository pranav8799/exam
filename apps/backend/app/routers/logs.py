"""Admin -> Logs: one timeline of everything the platform records, with filters.

Three sources, newest first:
- system: app_logs - warnings, errors and key events of every service (api, worker, worker-translation),
  written by app.services.app_log_service (kept 30 days; repeats within a minute folded into one row).
- paper:  exam_activity_logs - what happened to each paper (upload, extraction, translation, review,
  publish, vectors, similar lists, deletion), with who did it.
- ai:     llm_usage_events - AI requests. Failed requests are shown by default; successful ones only when
  asked for (ai_success=true), since a translation run makes thousands of them.

Filters: date range, minimum level, source, category, service, paper, text. Paged with a cursor (the time
of the last entry shown). Needs the "Logs" admin section.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.deps import require_admin_section
from app.db.models.exam_activity import ExamActivityLog
from app.db.models.llm_usage import LlmUsageEvent
from app.db.models.ops import AppLog
from app.db.models.user import User
from app.db.session import get_async_session

router = APIRouter(prefix="/admin/logs", tags=["Admin: Logs"])
admin_only = require_admin_section("admin.logs")

SOURCES = ("system", "paper", "ai")
LEVELS = ("INFO", "WARNING", "ERROR", "CRITICAL")
CATEGORIES = ("translation", "extraction", "review", "vectors", "papers", "payments", "auth", "notifications",
              "database", "ai", "api", "app")
# Paper activity stages per category, and back
STAGE_CATEGORY = {"upload": "extraction", "extraction": "extraction", "translation": "translation",
                  "review": "review", "publish": "review", "vectors": "vectors", "similar": "vectors",
                  "delete": "papers"}
PAPER_LEVEL = {"failed": "ERROR", "warning": "WARNING"}


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return _aware(dt).isoformat() if dt else None


def _ai_category(feature: str) -> str:
    f = (feature or "").lower()
    if "translat" in f:
        return "translation"
    if any(w in f for w in ("embed", "rerank", "similar", "search")):
        return "vectors"
    if any(w in f for w in ("extract", "vision", "ocr", "answer_key", "pdf")):
        return "extraction"
    return "ai"


def _min_rank(level: str) -> int:
    level = (level or "all").upper()
    return LEVELS.index(level) if level in LEVELS else 0


def _like(column, q: str):
    return func.lower(column).like(f"%{q.lower()}%")


def _system_entry(r: AppLog) -> Dict[str, Any]:
    return {
        "id": f"system:{r.id}", "source": "system", "time": _iso(r.created_at), "last_seen": _iso(r.last_seen_at),
        "level": r.level, "category": r.category, "service": r.service, "title": r.event or r.logger,
        "logger": r.logger, "event": r.event, "message": r.message, "exam_id": r.exam_id, "exam_label": None,
        "actor": None, "task_id": r.task_id, "details": r.details, "traceback": r.traceback,
        "repeat_count": r.repeat_count or 1,
    }


def _paper_entry(r: ExamActivityLog) -> Dict[str, Any]:
    return {
        "id": f"paper:{r.id}", "source": "paper", "time": _iso(r.created_at), "last_seen": None,
        "level": PAPER_LEVEL.get(r.status, "INFO"), "category": STAGE_CATEGORY.get(r.stage, "papers"),
        "service": r.source, "title": r.action, "logger": None, "event": r.action, "message": r.message,
        "exam_id": r.exam_id, "exam_label": r.exam_label,
        "actor": r.actor_email or r.actor_name, "task_id": None, "details": r.details, "traceback": None,
        "repeat_count": 1, "stage": r.stage, "status": r.status,
    }


def _ai_entry(r: LlmUsageEvent) -> Dict[str, Any]:
    ok = r.status == "ok"
    tokens = (r.input_tokens or 0) + (r.output_tokens or 0) + (r.thinking_tokens or 0)
    message = (f"{r.feature} · {r.model} · {tokens:,} tokens · ₹{(r.cost_inr or 0):.4f}"
               + (f" · {r.detail}" if r.detail else "") + (f" · {r.latency_ms} ms" if r.latency_ms else ""))
    if not ok:
        message = f"{r.feature} · {r.model} failed: {r.error or 'unknown error'}"
    return {
        "id": f"ai:{r.id}", "source": "ai", "time": _iso(r.created_at), "last_seen": None,
        "level": "INFO" if ok else "ERROR", "category": _ai_category(r.feature), "service": None,
        "title": f"AI {r.feature}", "logger": None, "event": None, "message": message, "exam_id": r.exam_id,
        "exam_label": None, "actor": None, "task_id": None,
        "details": {"model": r.model, "feature": r.feature, "detail": r.detail, "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens, "thinking_tokens": r.thinking_tokens,
                    "cost_inr": r.cost_inr, "cost_usd": r.cost_usd, "latency_ms": r.latency_ms,
                    "attempt_id": r.attempt_id, "user_id": r.user_id},
        "traceback": None, "repeat_count": 1,
    }


@router.get("", summary="Unified log timeline with filters")
async def list_logs(
    sources: str = Query(default="system,paper,ai", description="Comma-separated: system, paper, ai"),
    level: str = Query(default="all", description="Minimum level: all | warning | error"),
    category: Optional[str] = Query(default=None),
    service: Optional[str] = Query(default=None, description="System logs only: api, worker, ..."),
    q: Optional[str] = Query(default=None, description="Text to look for in the message"),
    exam_id: Optional[int] = Query(default=None),
    since: Optional[datetime] = Query(default=None),
    until: Optional[datetime] = Query(default=None),
    before: Optional[datetime] = Query(default=None, description="Cursor: entries older than this time"),
    ai_success: bool = Query(default=False, description="Also show successful AI requests"),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    wanted = [s.strip() for s in sources.split(",") if s.strip() in SOURCES]
    if not wanted:
        raise HTTPException(status_code=400, detail=f"sources must be among {', '.join(SOURCES)}")
    if category and category not in CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Unknown category '{category}'")
    rank = _min_rank(level)
    upper = min(d for d in (_aware(until), _aware(before)) if d) if (until or before) else None
    q = (q or "").strip()
    entries: List[Dict[str, Any]] = []
    more = False

    def window(stmt, created):
        if since:
            stmt = stmt.where(created >= _aware(since))
        if upper:
            stmt = stmt.where(created < upper)
        return stmt.order_by(created.desc()).limit(limit + 1)

    if "system" in wanted:
        stmt = select(AppLog).where(col(AppLog.level).in_(LEVELS[rank:]))
        if category:
            stmt = stmt.where(AppLog.category == category)
        if service:
            stmt = stmt.where(AppLog.service == service)
        if exam_id is not None:
            stmt = stmt.where(AppLog.exam_id == exam_id)
        if q:
            stmt = stmt.where(or_(_like(AppLog.message, q), _like(AppLog.logger, q), _like(func.coalesce(AppLog.event, ""), q)))
        rows = (await session.exec(window(stmt, col(AppLog.created_at)))).all()
        more |= len(rows) > limit
        entries += [_system_entry(r) for r in rows[:limit]]

    if "paper" in wanted and not service:
        statuses = [s for s, lv in (("failed", "ERROR"), ("warning", "WARNING")) if LEVELS.index(lv) >= rank]
        stmt = select(ExamActivityLog)
        if rank > 0:
            stmt = stmt.where(col(ExamActivityLog.status).in_(statuses))
        if category:
            stages = [s for s, c in STAGE_CATEGORY.items() if c == category]
            stmt = stmt.where(col(ExamActivityLog.stage).in_(stages or ["-"]))
        if exam_id is not None:
            stmt = stmt.where(ExamActivityLog.exam_id == exam_id)
        if q:
            stmt = stmt.where(or_(_like(ExamActivityLog.message, q), _like(ExamActivityLog.action, q),
                                  _like(func.coalesce(ExamActivityLog.exam_label, ""), q),
                                  _like(func.coalesce(ExamActivityLog.actor_email, ""), q)))
        rows = (await session.exec(window(stmt, col(ExamActivityLog.created_at)))).all()
        more |= len(rows) > limit
        entries += [_paper_entry(r) for r in rows[:limit]]

    if "ai" in wanted and not service:
        stmt = select(LlmUsageEvent)
        if not (ai_success and rank == 0):
            stmt = stmt.where(LlmUsageEvent.status != "ok")
        if exam_id is not None:
            stmt = stmt.where(LlmUsageEvent.exam_id == exam_id)
        if q:
            stmt = stmt.where(or_(_like(LlmUsageEvent.feature, q), _like(LlmUsageEvent.model, q),
                                  _like(func.coalesce(LlmUsageEvent.error, ""), q),
                                  _like(func.coalesce(LlmUsageEvent.detail, ""), q)))
        rows = (await session.exec(window(stmt, col(LlmUsageEvent.created_at)))).all()
        found = [_ai_entry(r) for r in rows[:limit]]
        if category:
            found = [e for e in found if e["category"] == category]
        more |= len(rows) > limit
        entries += found

    entries.sort(key=lambda e: e["time"] or "", reverse=True)
    if len(entries) > limit:
        more = True
        entries = entries[:limit]
    return {
        "entries": entries,
        "next_cursor": entries[-1]["time"] if more and entries else None,
    }


@router.get("/summary", summary="Counts for the Logs page header and filter choices")
async def summary(
    hours: int = Query(default=24, ge=1, le=24 * 30),
    _admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_async_session),
):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    by_level = dict((await session.exec(
        select(AppLog.level, func.sum(AppLog.repeat_count)).where(col(AppLog.created_at) >= since).group_by(AppLog.level)
    )).all())
    by_category = dict((await session.exec(
        select(AppLog.category, func.count()).where(col(AppLog.created_at) >= since, col(AppLog.level) != "INFO")
        .group_by(AppLog.category)
    )).all())
    by_service = dict((await session.exec(
        select(AppLog.service, func.count()).where(col(AppLog.created_at) >= since, col(AppLog.level) != "INFO")
        .group_by(AppLog.service)
    )).all())
    paper_failures = (await session.exec(
        select(func.count()).where(col(ExamActivityLog.created_at) >= since, ExamActivityLog.status == "failed")
    )).one()
    ai_errors = (await session.exec(
        select(func.count()).where(col(LlmUsageEvent.created_at) >= since, LlmUsageEvent.status != "ok")
    )).one()
    ai_cost = (await session.exec(
        select(func.coalesce(func.sum(LlmUsageEvent.cost_inr), 0)).where(col(LlmUsageEvent.created_at) >= since)
    )).one()
    services = sorted(s for s in (await session.exec(select(AppLog.service).distinct())).all() if s)
    latest_error = (await session.exec(
        select(AppLog).where(col(AppLog.level).in_(("ERROR", "CRITICAL"))).order_by(col(AppLog.created_at).desc()).limit(1)
    )).first()
    return {
        "hours": hours,
        "system": {"by_level": {k: int(v or 0) for k, v in by_level.items()},
                   "by_category": {k: int(v or 0) for k, v in by_category.items()},
                   "by_service": {k: int(v or 0) for k, v in by_service.items()}},
        "paper_failures": int(paper_failures or 0),
        "ai_errors": int(ai_errors or 0),
        "ai_cost_inr": round(float(ai_cost or 0), 2),
        "latest_error": _system_entry(latest_error) if latest_error else None,
        "services": services,
        "categories": list(CATEGORIES),
        "sources": list(SOURCES),
        "retention_days": 30,
    }
