# ExamPlanner backend

FastAPI service behind every ExamPlanner app, plus the Celery workers that turn exam PDFs into questions and run translations. Setup, tests and deployment are in the [main README](../../readme.md).

## Run

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.fastapi_server:app --reload --port 8000   # http://localhost:8000
uv run worker.py                                             # background jobs, needs Redis
```

Settings come from the repo-root `.env` (see `.env.example`).

## Layout

| Path | What it holds |
| --- | --- |
| `app/fastapi_server.py` | App entry point |
| `app/routers/` | HTTP endpoints, under `/api/v1` |
| `app/services/` | Business logic |
| `app/db/models/`, `app/schemas/` | Database models, request and response shapes |
| `app/core/deps.py` | Sign-in, role and plan checks used by the endpoints |
| `app/pipeline/` | PDF extraction ([README](app/pipeline/README.md)) |
| `app/engine/` | Test reports and analytics |
| `app/tasks/` | Celery app, queues and tasks |
| `app/scripts/` | Maintenance scripts, run with `uv run python -m app.scripts.<name>` |
| `alembic/versions/` | Database migrations |
| `tests/` | Pytest suite |

## Plan access

`app/services/free_plan.py` is the one place that decides what a student can use. Endpoints use these checks:

| Check | Lets in |
| --- | --- |
| `require_pro_feature` (planner, challenges) | Plan 1, Plan 2, staff |
| `require_current_affairs` | Plan 2, staff |
| `free_plan.has_analytics` | Paid plans, staff, and free students with free questions left |

`GET /api/v1/users/me/free-usage` returns the free questions a student has left. A blocked request gets a 403 with a code: `FREE_QUOTA_REACHED`, `FREE_PLAN_ANALYSIS_LOCKED`, `PLAN2_CURRENT_AFFAIRS`, `PRO_STUDY_PLANNER` or `PRO_CHALLENGES`.

## Migrations

```bash
uv run alembic revision -m "short description"
uv run alembic heads        # must show exactly one head
```

Follow `down_revision`, not the file number: `085_two_plan_model` runs after `087_translation_runs_and_app_logs`. Railway runs `alembic upgrade head` before each API release.
