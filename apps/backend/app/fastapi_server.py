import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config.settings import settings
from app.db.session import async_init_db, warm_connection_pool
from app.core.exceptions import BaseAppException
from app.config.logger import setup_logger

logger = setup_logger("FastAPIServer")


from app.routers.auth import router as auth_router
from app.routers.users import router as users_router
from app.routers.practice import router as practice_router
from app.routers.leaderboard import router as leaderboard_router
from app.routers.milestones import router as milestones_router
from app.routers.translations import router as translations_router
from app.routers.business_metrics import router as business_metrics_router
from app.routers.exam_marking import router as exam_marking_router
from app.routers.revision import router as revision_router
from app.routers.mistakes import router as mistakes_router
from app.routers.admin_planner import router as admin_planner_router
from app.routers.planner import router as planner_router, public_router as public_planner_router
from app.routers.admin import router as admin_router
from app.routers.exams import router as exams_router
from app.routers.questions import router as questions_router
from app.routers.analytics import router as analytics_router
from app.routers.review import router as review_router
from app.routers.webhooks import router as webhooks_router
from app.routers.pipeline import router as pipeline_router
from app.routers.study_plan import router as study_plan_router
from app.routers.attempts import router as attempts_router
from app.routers.search import router as search_router
from app.routers.syllabus import router as syllabus_router
from app.routers.notifications import router as notifications_router
from app.routers.testimonials import router as testimonials_router
from app.routers.question_reports import router as question_reports_router
from app.routers.feedback import router as feedback_router
from app.routers.roles import router as roles_router
from app.routers.teacher import teacher_router, admin_teacher_router
from app.routers.current_affairs import router as current_affairs_router, public_router as public_current_affairs_router
from app.routers.current_affairs_uploads import router as current_affairs_uploads_router
from app.routers.exam_types import router as exam_types_router
from app.routers.admin_notifications import router as admin_notifications_router
from app.routers.challenges import router as challenges_router
from app.routers.site_settings import router as site_settings_router
from app.routers.search_index import router as search_index_router
from app.routers.exam_activity import router as exam_activity_router
from app.routers.logs import router as logs_router
from app.routers.admin_plans import router as admin_plans_router
from app.routers.admin_discounts import admin_router as admin_discounts_router, public_router as discounts_public_router
from app.routers.admin_grants import router as admin_grants_router
from app.routers.admin_grants import router as admin_grants_router
from app.routers.public_plans import router as public_plans_router
from app.routers.public_exams import router as public_exams_router
from app.routers.public_questions import router as public_questions_router
from app.routers.payments import router as payments_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.config.settings import assert_production_secrets

    assert_production_secrets(settings)
    await async_init_db()
    await warm_connection_pool()

    # Central log (Admin -> Logs): warnings, errors and key events of this service go to app_logs
    try:
        from app.services.app_log_service import install as install_central_log
        install_central_log()
    except Exception as err:
        logger.warning(f"Central log not started: {err}")

    # Detect and mark interrupted pipeline runs on server startup
    try:
        from app.db.session import async_session_factory
        from app.db.models.pipeline_run import PipelineRun
        from sqlmodel import select
        async with async_session_factory() as session:
            stuck_stmt = select(PipelineRun).where(
                PipelineRun.status.in_(["RUNNING", "INITIALIZING", "PROCESSING"])
            )
            stuck_runs = (await session.exec(stuck_stmt)).all()
            if stuck_runs:
                logger.warning(
                    f"⚠️ Detected {len(stuck_runs)} interrupted pipeline run(s) from previous server session. Marking as INTERRUPTED for admin review/resume."
                )
                for run in stuck_runs:
                    run.status = "INTERRUPTED"
                    run.current_step = "INTERRUPTED_BY_SERVER_RELOAD"
                    session.add(run)
                await session.commit()
    except Exception as err:
        logger.warning(f"Could not check interrupted pipeline runs on startup: {err}")

    try:
        from app.services.daily_scheduler_service import start_daily_midnight_scheduler
        start_daily_midnight_scheduler()
    except Exception as err:
        logger.warning(f"Could not start daily midnight scheduler: {err}")

    try:
        from app.services.weekly_email_service import start_weekly_email_scheduler
        start_weekly_email_scheduler()
    except Exception as err:
        logger.warning(f"Could not start weekly email scheduler: {err}")

    # Catch up on subscriptions that ended while the server was down (it also runs nightly)
    try:
        import asyncio
        from app.services.subscription_expiry_service import run_expiry_job
        asyncio.create_task(run_expiry_job())
    except Exception as err:
        logger.warning(f"Could not run the subscription expiry check: {err}")

    logger.info("Application startup complete. Uvicorn server is ready to accept connections.")
    try:
        yield
    finally:
        try:
            from app.services.daily_scheduler_service import stop_daily_midnight_scheduler
            stop_daily_midnight_scheduler()
        except Exception:
            pass
        try:
            from app.services.weekly_email_service import stop_weekly_email_scheduler
            stop_weekly_email_scheduler()
        except Exception:
            pass

        logger.info("🧹 Server shutdown initiated. Cleaning up temporary upload directories and PDF cache...")
        from pathlib import Path
        import shutil

        temp_roots = [
            Path("./temp_uploads").resolve(),
            Path("./temp_pdf_cache").resolve(),
            Path("./temp_answer_keys").resolve(),
        ]
        for folder in temp_roots:
            if folder.exists() and folder.is_dir():
                for item in folder.iterdir():
                    try:
                        if item.is_file() or item.is_symlink():
                            item.unlink()
                        elif item.is_dir():
                            shutil.rmtree(item, ignore_errors=True)
                    except Exception as e:
                        logger.warning(f"Could not clean up temporary item '{item}': {e}")

        # Cleanly shut down any multiprocessing / loky reusable executors and collect garbage
        try:
            from joblib.externals.loky import get_reusable_executor
            get_reusable_executor().shutdown(wait=False, kill_workers=True)
        except Exception:
            pass
        try:
            import gc
            gc.collect()
        except Exception:
            pass


_IS_PRODUCTION = settings.ENVIRONMENT.lower() in ("production", "prod")

# Error tracking: unhandled exceptions (and the stack, request path, release) go to Sentry. Off without a DSN.
if settings.SENTRY_DSN:
    import logging
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger_for_sentry_logs

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        # No emails, IPs, cookies or request bodies.
        send_default_pii=False,
        # Log lines go to Sentry Logs, linked to the request's trace. Every logger is covered (the integration
        # hooks logging itself), so the setup_logger() loggers need no handler of their own.
        enable_logs=settings.SENTRY_ENABLE_LOGS,
        integrations=[
            LoggingIntegration(
                sentry_logs_level=getattr(logging, settings.SENTRY_LOGS_LEVEL.upper(), logging.INFO)
            )
        ],
    )
    # One line per request duplicates what the traces already show.
    ignore_logger_for_sentry_logs("uvicorn.access")

app = FastAPI(
    title=settings.PROJECT_NAME,
    # API docs are for development; do not publish the schema of a production API.
    openapi_url=None if _IS_PRODUCTION else f"{settings.API_V1_STR}/openapi.json",
    docs_url=None if _IS_PRODUCTION else "/docs",
    redoc_url=None if _IS_PRODUCTION else "/redoc",
    lifespan=lifespan,
)

_DEV_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://localhost:4174",
]


def build_cors_origins() -> list[str]:
    """Explicit allowlist: local dev origins, FRONTEND_URL and CORS_ALLOWED_ORIGINS. Never a wildcard."""
    extra = [o.strip().rstrip("/") for o in settings.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
    origins = [*_DEV_ORIGINS, settings.FRONTEND_URL.rstrip("/"), *extra]
    return sorted({o for o in origins if o and o != "*"})


# CORS: production traffic is same-origin through the web proxies, so this mainly serves local dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=build_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Custom App Exception Handler
@app.exception_handler(BaseAppException)
async def custom_app_exception_handler(request: Request, exc: BaseAppException):
    logger.warning(f"Domain exception on {request.url.path}: {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "error_type": exc.__class__.__name__},
    )


# Global Fallback Exception Handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(
        f"Unhandled internal server error on {request.url.path}: {exc}", exc_info=True
    )
    content = {"detail": "An internal server error occurred."}
    if not _IS_PRODUCTION:
        # The exception text can hold SQL, paths or data: show it only outside production.
        content["error"] = str(exc)
    return JSONResponse(status_code=500, content=content)


# Mount uploads directory for static access
upload_dir = os.path.join(os.getcwd(), "uploads")
os.makedirs(upload_dir, exist_ok=True)
app.mount("/static/uploads", StaticFiles(directory=upload_dir), name="uploads")


# Register API Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
# Before users_router, whose /users/{user_id} would otherwise capture /users/username-available
app.include_router(leaderboard_router, prefix=settings.API_V1_STR)
app.include_router(users_router, prefix=settings.API_V1_STR)
app.include_router(practice_router, prefix=settings.API_V1_STR)
app.include_router(milestones_router, prefix=settings.API_V1_STR)
app.include_router(translations_router, prefix=settings.API_V1_STR)
app.include_router(business_metrics_router, prefix=settings.API_V1_STR)
app.include_router(exam_marking_router, prefix=settings.API_V1_STR)
app.include_router(revision_router, prefix=settings.API_V1_STR)
app.include_router(mistakes_router, prefix=settings.API_V1_STR)
app.include_router(admin_router, prefix=settings.API_V1_STR)
app.include_router(exams_router, prefix=settings.API_V1_STR)
app.include_router(questions_router, prefix=settings.API_V1_STR)
app.include_router(analytics_router, prefix=settings.API_V1_STR)
app.include_router(review_router, prefix=settings.API_V1_STR)
app.include_router(webhooks_router, prefix=settings.API_V1_STR)
app.include_router(pipeline_router, prefix=settings.API_V1_STR)
app.include_router(study_plan_router, prefix=settings.API_V1_STR)
app.include_router(planner_router, prefix=settings.API_V1_STR)
app.include_router(public_planner_router, prefix=settings.API_V1_STR)
app.include_router(attempts_router, prefix=settings.API_V1_STR)
app.include_router(search_router, prefix=settings.API_V1_STR)
app.include_router(syllabus_router, prefix=settings.API_V1_STR)
app.include_router(notifications_router, prefix=settings.API_V1_STR)
app.include_router(testimonials_router, prefix=settings.API_V1_STR)
app.include_router(question_reports_router, prefix=settings.API_V1_STR)
app.include_router(feedback_router, prefix=settings.API_V1_STR)
app.include_router(roles_router, prefix=settings.API_V1_STR)
app.include_router(teacher_router, prefix=settings.API_V1_STR)
app.include_router(admin_teacher_router, prefix=settings.API_V1_STR)
# Before current_affairs_router: /current-affairs/uploads must not be read as /current-affairs/{id}
app.include_router(current_affairs_uploads_router, prefix=settings.API_V1_STR)
app.include_router(current_affairs_router, prefix=settings.API_V1_STR)
app.include_router(public_current_affairs_router, prefix=settings.API_V1_STR)
app.include_router(exam_types_router, prefix=settings.API_V1_STR)
app.include_router(admin_notifications_router, prefix=settings.API_V1_STR)
app.include_router(admin_planner_router, prefix=settings.API_V1_STR)
app.include_router(challenges_router, prefix=settings.API_V1_STR)
app.include_router(site_settings_router, prefix=settings.API_V1_STR)
app.include_router(search_index_router, prefix=settings.API_V1_STR)
app.include_router(exam_activity_router, prefix=settings.API_V1_STR)
app.include_router(logs_router, prefix=settings.API_V1_STR)
# Premium plan, discounts & manual grants
app.include_router(admin_plans_router, prefix=settings.API_V1_STR)
app.include_router(admin_discounts_router, prefix=settings.API_V1_STR)
app.include_router(discounts_public_router, prefix=settings.API_V1_STR)
app.include_router(admin_grants_router, prefix=settings.API_V1_STR)
app.include_router(public_plans_router, prefix=settings.API_V1_STR)
app.include_router(public_exams_router, prefix=settings.API_V1_STR)
app.include_router(public_questions_router, prefix=settings.API_V1_STR)
app.include_router(payments_router, prefix=settings.API_V1_STR)



@app.get(f"{settings.API_V1_STR}/health")
async def health():
    """Uptime check: 200 when the API can reach the database, 503 otherwise."""
    from sqlalchemy import text
    from app.db.session import managed_async_session

    try:
        async with managed_async_session(max_retries=1) as session:
            await session.exec(text("SELECT 1"))
    except Exception as err:
        logger.error(f"Health check: database unreachable: {err}")
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return {"status": "ok", "database": "ok"}


@app.get("/")
def root():
    return {
        "project": settings.PROJECT_NAME,
        "status": "online",
        "docs": "/docs",
        "redoc": "/redoc",
    }
# Trigger CI pipeline for Redis connection fix
