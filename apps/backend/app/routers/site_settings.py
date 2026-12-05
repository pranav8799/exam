from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_async_session
from app.db.models.user import User, UserRole
from app.core.deps import require_roles, require_admin_section
from app.schemas.site_settings import (
    FreeTrialSettingsOut,
    FreeTrialSettingsUpdate,
    SimilarQuestionsSettingsOut,
    SimilarQuestionsSettingsUpdate,
    ThemeOut,
    ThemeUpdatePayload,
)
from app.services.site_settings_service import SiteSettingsService

router = APIRouter(prefix="/site-settings", tags=["Site Settings"])


@router.get("/theme", response_model=ThemeOut)
async def get_active_theme(session: AsyncSession = Depends(get_async_session)):
    return await SiteSettingsService(session).get_theme()


@router.put("/theme", response_model=ThemeOut)
async def update_active_theme(
    payload: ThemeUpdatePayload,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.theme")),
):
    try:
        return await SiteSettingsService(session).set_theme(payload.theme_name, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.get("/similar-questions", response_model=SimilarQuestionsSettingsOut)
async def get_similar_questions_settings(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.similar_questions")),
):
    """How many similar questions students see per question."""
    return await SiteSettingsService(session).get_similar_questions_settings()


@router.put("/similar-questions", response_model=SimilarQuestionsSettingsOut)
async def update_similar_questions_settings(
    payload: SimilarQuestionsSettingsUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.similar_questions")),
):
    try:
        return await SiteSettingsService(session).set_similar_questions_limit(
            payload.similar_questions_limit, current_user.id
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.get("/free-trial", response_model=FreeTrialSettingsOut)
async def get_free_trial_settings(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.users")),
):
    """How many days after sign-up a new student gets every Pro feature for free."""
    return await SiteSettingsService(session).get_free_trial_settings()


@router.put("/free-trial", response_model=FreeTrialSettingsOut)
async def update_free_trial_settings(
    payload: FreeTrialSettingsUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_admin_section("admin.users")),
):
    try:
        return await SiteSettingsService(session).set_free_trial_days(payload.free_trial_days, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
