# ExamPlanner

ExamPlanner (examplanner.in) is a practice and analytics platform for competitive exams such as UPSC and MPSC. Students take previous-year papers and mock tests, see solutions, and get detailed performance reports. Staff upload exam PDFs, which an AI pipeline turns into reviewed questions and solutions.

## Repository layout

| Path | What it is | Stack | Dev port |
| --- | --- | --- | --- |
| `apps/backend` | API, exam ingestion pipeline, analytics | FastAPI, SQLModel, Alembic, Celery | 8000 |
| `apps/frontend` | Student, teacher and admin web app | React 18, Vite | 3000 |
| `apps/marketing` | Public SEO pages (home, pricing, exams, current affairs, legal) | Astro (SSR) | 4321 |
| `apps/superadmin` | Separate Super Admin app | React 18, Vite | 3001 |
| `deploy/nginx` | Host nginx config for running on your own server | nginx | |
| `docs/`, `specs/` | Specs, architecture and onboarding notes | | |

`apps/frontend` and `apps/superadmin` are npm workspaces of the root `package.json`.

## Local development

### Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- Docker, for Postgres (Redis is optional)

### 1. Configuration

```bash
cp .env.example .env
```

The backend and the frontend both read the **repo-root `.env`**. `apps/frontend/.env` can override frontend values. For local work, set at least:

```dotenv
DATABASE_URL=postgresql://examplanner:examplanner@localhost:5432/examplanner_dev
VITE_CLERK_PUBLISHABLE_KEY=pk_test_...   # Google sign-in on the frontend
CLERK_SECRET_KEY=sk_test_...             # Google sign-in on the backend (required)
```

`.env.example` lists every setting, including the LLM provider, storage, cache, Celery and security options. Never commit `.env` files or service-account keys.

### 2. Database

```bash
docker compose up -d postgres       # Postgres 16 on localhost:5432
cd apps/backend
uv sync
uv run alembic upgrade head
```

To get the full set of local services (Redis, MinIO, Flower, Redis UIs), use `docker-compose.dev.yml` instead.

### 3. Run the apps

```bash
# API, from apps/backend
uv run uvicorn app.fastapi_server:app --reload --port 8000

# Web app, from the repo root
npm install
npm run dev --workspace apps/frontend      # http://localhost:3000, proxies /api to :8000

# Optional
npm run dev --workspace apps/superadmin    # http://localhost:3001
cd apps/marketing && npm install && npm run dev   # http://localhost:4321

# Background pipeline worker (needs Redis), from apps/backend
uv run worker.py
```

To create a Super Admin, run `uv run python -m app.scripts.init_superadmin` from `apps/backend` with `SUPERADMIN_EMAIL` and `SUPERADMIN_PASSWORD` set. See [docs/SUPERADMIN_APP_AND_STAFF_ONBOARDING.md](docs/SUPERADMIN_APP_AND_STAFF_ONBOARDING.md).

## Plans and access

| | Free | Plan 1 | Plan 2 |
| --- | --- | --- | --- |
| Price | ₹0 | ₹199/month or ₹1,799/year | ₹299/month or ₹2,499/year |
| PYQ Simulation (tests) | 100 questions, one time | Unlimited | Unlimited |
| Analyse & Practice PYQs | 25 questions, one time | Unlimited | Unlimited |
| Analytics | While any free question is left | Yes | Yes |
| Study planner, challenges | No | Yes | Yes |
| Current affairs | Headlines on the public site | Headlines on the public site | Full articles |
| Mistake notebook, bookmarks | Yes | Yes | Yes |

There is no free trial, and free questions never reset. The rules live in [free_plan.py](apps/backend/app/services/free_plan.py), and migration `085_two_plan_model` creates the plans. Details: [premium_flow_readme.md](premium_flow_readme.md).

## Authentication

- **Students** sign in with email and password, or with **Google**. Google sign-in goes through Clerk, and **Clerk is used for nothing else.** The frontend sends the Clerk token once to `POST /api/v1/auth/clerk-exchange`. The backend verifies it against our Clerk instance, reads the user's verified Google email from Clerk's API, and issues its own session tokens. Email fields sent by the browser are ignored.
- **Admins and teachers** sign in with email and password on the main app. They are created by a Super Admin and must change their temporary password on first sign-in.
- **Super Admins** sign in only through `apps/superadmin`, with a password and an authenticator app (TOTP).
- Every other API call uses the backend's own JWT. The refresh token is kept in an HttpOnly cookie.

## Tests

```bash
cd apps/backend
uv run pytest tests
```

Most tests use in-memory SQLite. Known failures that don't point to a bug in your change:

- `test_admin_notifications.py` and `test_bookmarks.py` need a running Postgres (`DATABASE_URL`).
- `test_llm_factory.py` expects the default Gemini model, so it fails if your `.env` sets another one.
- `test_auth.py` (refresh token), `test_exam_deletion_and_overwrite.py` (delete endpoint) and `test_reminders_search_mistakes.py` (search, mistake notebook) each have tests that currently fail and still need fixing.

Type-check and build the web apps:

```bash
npm run build --workspace apps/frontend
npm run build --workspace apps/superadmin
cd apps/marketing && npm run build
```

## Deployment

Production runs on Railway. **Every push to `main` deploys**, so `main` must always be ready to go live. Do the work on a branch, run the tests and builds above, then merge.

| Railway service | Built from | Rebuilds when these change |
| --- | --- | --- |
| `api` | `apps/backend` | `apps/backend/**` |
| `worker` | `apps/backend`, Celery queue `extraction` | `apps/backend/**` |
| `worker-translation` | `apps/backend`, Celery queues `translation,celery` | `apps/backend/**` |
| `web` | `apps/frontend` (examplanner.in) | `apps/frontend/**` |
| `marketing` | `apps/marketing` | `apps/marketing/**`, `apps/frontend/src/**` |
| `superadmin` | `apps/superadmin` (superadmin.examplanner.in) | `apps/superadmin/**` |

Postgres, Redis and the uploads bucket are also on Railway.

- **Migrations** run on their own: `api` runs `alembic upgrade head` before each release. If a migration fails, the release stops and the previous version stays live. Keep a single migration head (`uv run alembic heads`).
- **Undo a bad release**: roll back the service to its previous deployment in Railway, then revert the commit on `main`. A rollback doesn't undo a migration.
- **Queues**: the two worker start commands are set in Railway, not in the repo.
- **Settings** (variables) are set per service in Railway. Never commit them.

To run on your own server instead, use [docker-compose.prod.yml](docker-compose.prod.yml) with the host nginx config in [deploy/nginx/examplanner.in.conf](deploy/nginx/examplanner.in.conf). Keep every container port on `127.0.0.1`: Docker's published ports bypass `ufw`.

Production checklist:

- `ENVIRONMENT=production` and a long random `SECRET_KEY`. The API refuses to start in production with the default key.
- `CLERK_SECRET_KEY` set, otherwise Google sign-in returns 503. `CLERK_AUTHORIZED_PARTIES=https://examplanner.in` is optional but recommended.
- `COOKIE_SECURE=true` when served over HTTPS.
- Outside Railway, run `alembic upgrade head` before starting a new API image.

## Running the admin

The step-by-step guide for admins is [docs/ADMIN_PAPER_PIPELINE_GUIDE.md](docs/ADMIN_PAPER_PIPELINE_GUIDE.md): uploading a PDF, extraction, review, publishing, vectors, similar lists, translation, the activity log and the Logs page. The short version:

1. **Upload & Exam Pipeline**: upload the PDF. Extraction runs on its own; watch the paper's row.
2. **Question & Solution QA**: approve or fix every question, then **Approve & Publish Package**.
3. **Similar Questions** → **Build vectors**, then **Build similar lists**, once per batch of papers.
4. **Translations**: Hindi and Marathi are **only translated when you start a run**. Nothing translates after an upload, on a schedule or when a student opens a paper (they see English until then). The page shows the funnel (papers → questions → translated → left), coverage per language, and the estimated cost of what is left. Pick papers, languages and parts, set a spending cap and start the run. It shows progress and spend live, can be stopped, and stops on its own at the cap or when Gemini reports no credit or a bad key.
5. **Logs**: one timeline of warnings, errors and key events from the API and workers, paper activity and failed AI requests. Filter it by date, level, source, section, service, paper or text. Entries are kept 30 days.

Deleting a paper (**Upload & Exam Pipeline** → delete, or **Overwrite** on re-upload) removes its questions, options, passages, translations, explanations, answer keys, review tasks, attempts and responses, bookmarks, reports, vectors and similar lists, its generated test and its syllabus. Its activity log and AI usage records are kept as history. The uploaded PDF file in storage is not deleted.

## Security rules for contributors

- Every endpoint that takes a user, attempt or other per-user ID must check that the caller owns it, or that the caller is staff. For an object owned by someone else, return 404, not 403, so its existence isn't confirmed.
- Whole-exam answer data (`/exams/{id}/review-questions`, `/solutions`, `/integrity-questions`) is staff-only. Per-question solutions are public so guests can practise, and nginx rate-limits them.
- Admin-only jobs and triggers need `require_roles` or `require_admin_section`.
- Don't render user or question content with `dangerouslySetInnerHTML`. Use `ReactMarkdown`, which doesn't render raw HTML.
- Don't commit secrets, logs, database dumps or one-off scripts. Put maintenance scripts in `apps/backend/app/scripts/`.

## More docs

- App READMEs: [backend](apps/backend/README.md), [frontend](apps/frontend/README.md), [marketing](apps/marketing/README.md), [superadmin](apps/superadmin/README.md)
- [premium_flow_readme.md](premium_flow_readme.md): plans, payments and discounts
- [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md): product overview
- [docs/architecture_diagram.md](docs/architecture_diagram.md) and [docs/database_diagram.md](docs/database_diagram.md)
- [docs/BRANCHING_STRATEGY.md](docs/BRANCHING_STRATEGY.md)
- [docs/ADMIN_PAPER_PIPELINE_GUIDE.md](docs/ADMIN_PAPER_PIPELINE_GUIDE.md): admin guide, from a PDF to a paper students can take, translation runs and the Logs page
- [docs/celery_pipeline_integration_guide.md](docs/celery_pipeline_integration_guide.md): exam ingestion pipeline
- [HLD_LLD_BACKEND.md](HLD_LLD_BACKEND.md) and [HLD_LLD_FRONTEND.md](HLD_LLD_FRONTEND.md)
