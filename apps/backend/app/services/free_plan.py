"""Plans and what each one opens.

Free (signed in, no paid plan): one-time free questions that never reset:
  - 100 answers in tests (PYQ Simulation: ExamQuestionResponse.answered_at, set the first time a question in
    an attempt is answered; changing that answer later is free),
  - 25 answers on the practice page (Analyse & Practice PYQs: PracticeAnswer rows; answering the same question
    again the same day is free).
  Analytics (post-test analysis, AI summary, skill reports) is open while any free question is left, and locks
  once both are used up. The study planner, challenges and current affairs are paid features.
Plan 1: unlimited questions, analytics, study planner, challenges.
Plan 2: everything in Plan 1, plus current affairs.

A plan's level is `metadata_json["level"]` (1 or 2) on SubscriptionPlan. Plans created before the two-plan
model have no level and count as Plan 2, so earlier Pro subscribers keep every feature they paid for.
Staff are never limited. There is no free trial.
"""
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models.user import SubscriptionTier, User, UserRole

FREE_TEST_QUESTION_LIMIT = 100      # PYQ Simulation (tests)
FREE_PRACTICE_QUESTION_LIMIT = 25   # Analyse & Practice PYQs (practice page)

PLAN_FREE, PLAN_1, PLAN_2 = 0, 1, 2
LEGACY_PLAN_LEVEL = PLAN_2

IST = timezone(timedelta(hours=5, minutes=30))

QUOTA_CODE = "FREE_QUOTA_REACHED"
ANALYSIS_LOCKED_CODE = "FREE_PLAN_ANALYSIS_LOCKED"
CURRENT_AFFAIRS_LOCKED_CODE = "PLAN2_CURRENT_AFFAIRS"

TESTS, PRACTICE = "tests", "practice"
_LIMITS = {TESTS: FREE_TEST_QUESTION_LIMIT, PRACTICE: FREE_PRACTICE_QUESTION_LIMIT}


def ist_day_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Start of today and start of tomorrow in IST, as UTC-aware datetimes."""
    now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    start = datetime.combine(now_ist.date(), time.min, tzinfo=IST)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def plan_level_of(plan: Any) -> int:
    """Level a subscription plan opens: 1 or 2 from its metadata; older plans without one count as Plan 2."""
    meta = getattr(plan, "metadata_json", None) or {}
    try:
        level = int(meta.get("level"))
    except (TypeError, ValueError):
        return LEGACY_PLAN_LEVEL
    return level if level in (PLAN_1, PLAN_2) else LEGACY_PLAN_LEVEL


async def plan_level(session: AsyncSession, user: User) -> int:
    """0 = free, 1 = Plan 1, 2 = Plan 2. Staff get everything."""
    if user.role != UserRole.STUDENT:
        return PLAN_2
    from app.services.user_service import get_subscription_tier

    if await get_subscription_tier(session, user.id) != SubscriptionTier.PREMIUM.value:
        return PLAN_FREE

    from app.db.models.subscription import SubscriptionPlan, SubscriptionStatus, UserSubscription

    rows = (await session.exec(
        select(SubscriptionPlan, UserSubscription.current_period_end)
        .join(UserSubscription, col(UserSubscription.plan_id) == col(SubscriptionPlan.id))
        .where(UserSubscription.user_id == user.id, UserSubscription.status == SubscriptionStatus.ACTIVE)
    )).all()
    if not rows:
        # Premium on the profile without a subscription row (older grants): keep full access
        return LEGACY_PLAN_LEVEL
    now = datetime.now(timezone.utc)
    running = [plan for plan, end in rows if end is not None and _aware(end) > now]
    # Only ended ones left: the daily expiry job will move the student to Free; until then keep their plan
    return max(plan_level_of(p) for p in (running or [plan for plan, _ in rows]))


async def is_limited(session: AsyncSession, user: User) -> bool:
    """True for students without a paid plan (they have only the free questions)."""
    return await plan_level(session, user) == PLAN_FREE


async def has_current_affairs(session: AsyncSession, user: User) -> bool:
    return await plan_level(session, user) >= PLAN_2


async def _answered(session: AsyncSession, user_id: int, bucket: str) -> int:
    """Answers counted toward a free bucket, all time."""
    from app.db.models.analytics import ExamAttempt, ExamQuestionResponse, PracticeAnswer

    if bucket == TESTS:
        stmt = (
            select(func.count(ExamQuestionResponse.id))
            .join(ExamAttempt, col(ExamQuestionResponse.attempt_id) == col(ExamAttempt.id))
            .where(ExamAttempt.user_id == user_id, col(ExamQuestionResponse.answered_at).is_not(None))
        )
    else:
        stmt = select(func.count(PracticeAnswer.id)).where(PracticeAnswer.user_id == user_id)
    return int((await session.exec(stmt)).one() or 0)


async def remaining(session: AsyncSession, user: User, bucket: str) -> Optional[int]:
    """Free answers left in a bucket (TESTS or PRACTICE); None when the user has a paid plan."""
    if not await is_limited(session, user):
        return None
    return max(0, _LIMITS[bucket] - await _answered(session, user.id, bucket))


async def free_usage(session: AsyncSession, user: User) -> Dict[str, Any]:
    """What a student has left. `analytics` is True while analytics is open to them.

    {"limited", "plan_level", "analytics", "tests": {limit, used, remaining} | None, "practice": {...} | None}
    """
    level = await plan_level(session, user)
    if level != PLAN_FREE:
        return {"limited": False, "plan_level": level, "analytics": True, "tests": None, "practice": None}
    buckets = {}
    for bucket, limit in _LIMITS.items():
        used = await _answered(session, user.id, bucket)
        buckets[bucket] = {"limit": limit, "used": used, "remaining": max(0, limit - used)}
    return {
        "limited": True,
        "plan_level": PLAN_FREE,
        "analytics": any(b["remaining"] > 0 for b in buckets.values()),
        **buckets,
    }


async def has_analytics(session: AsyncSession, user: User) -> bool:
    """Paid plans and staff always; free students while any free question is left."""
    if not await is_limited(session, user):
        return True
    for bucket, limit in _LIMITS.items():
        if await _answered(session, user.id, bucket) < limit:
            return True
    return False


def quota_error(bucket: str) -> HTTPException:
    where = "PYQ Simulation" if bucket == TESTS else "Analyse & Practice"
    limit = _LIMITS[bucket]
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": QUOTA_CODE,
            "bucket": bucket,
            "limit": limit,
            "message": f"You've used your {limit} free {where} questions. Subscribe to keep practising.",
        },
    )


def analysis_locked_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": ANALYSIS_LOCKED_CODE,
            "message": "You've used all your free questions, so analytics is locked. Subscribe to unlock it. "
                       "Your score, answers and explanations stay free.",
        },
    )


def current_affairs_locked_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": CURRENT_AFFAIRS_LOCKED_CODE, "message": "Current affairs is part of Plan 2."},
    )
