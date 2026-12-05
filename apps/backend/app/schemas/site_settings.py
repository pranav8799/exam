from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models.site_settings import (
    MAX_FREE_TRIAL_DAYS,
    MAX_SIMILAR_QUESTIONS_LIMIT,
    MIN_FREE_TRIAL_DAYS,
    MIN_SIMILAR_QUESTIONS_LIMIT,
)

ALLOWED_THEMES = {"crimson", "ocean", "forest", "royal"}


class SimilarQuestionsSettingsOut(BaseModel):
    """How many similar questions students see per question (admin dashboard setting)."""

    similar_questions_limit: int
    min_limit: int = MIN_SIMILAR_QUESTIONS_LIMIT
    max_limit: int = MAX_SIMILAR_QUESTIONS_LIMIT
    updated_at: Optional[datetime] = None


class SimilarQuestionsSettingsUpdate(BaseModel):
    similar_questions_limit: int = Field(ge=MIN_SIMILAR_QUESTIONS_LIMIT, le=MAX_SIMILAR_QUESTIONS_LIMIT)


class FreeTrialSettingsOut(BaseModel):
    """Days after sign-up a new student gets every Pro feature (admin dashboard setting; 0 = no trial)."""

    free_trial_days: int
    min_days: int = MIN_FREE_TRIAL_DAYS
    max_days: int = MAX_FREE_TRIAL_DAYS
    updated_at: Optional[datetime] = None


class FreeTrialSettingsUpdate(BaseModel):
    free_trial_days: int = Field(ge=MIN_FREE_TRIAL_DAYS, le=MAX_FREE_TRIAL_DAYS)


class ThemeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    theme_name: str
    updated_at: datetime


class ThemeUpdatePayload(BaseModel):
    theme_name: str

    @field_validator("theme_name")
    @classmethod
    def validate_theme_name(cls, value: str) -> str:
        if value not in ALLOWED_THEMES:
            raise ValueError(
                f"theme_name must be one of {sorted(ALLOWED_THEMES)}"
            )
        return value
