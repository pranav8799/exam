# ExamPlanner web app

React 18 and Vite app for students, teachers and admins (examplanner.in). The public pages are in [apps/marketing](../marketing/README.md), and Super Admins use [apps/superadmin](../superadmin/README.md). Setup and deployment are in the [main README](../../readme.md).

## Run

From the repo root:

```bash
npm install
npm run dev --workspace apps/frontend      # http://localhost:3000, proxies /api to :8000
npm run build --workspace apps/frontend    # type-check and build
```

## Layout

| Path | What it holds |
| --- | --- |
| `src/pages/` | One component per screen |
| `src/components/` | Shared, student, admin and landing components. Marketing also renders `components/landing/` |
| `src/services/` | API calls |
| `src/utils/access.ts` | What the signed-in student's plan opens |
| `src/i18n/` | Interface and exam text in other languages |
| `nginx.conf`, `docker-entrypoint.d/` | Production web server: serves the app, proxies `/api`, routes marketing pages |

The app hides or locks features by plan, but the backend makes the real decision on every request.

## Settings

Read at build time from the repo-root `.env`; `apps/frontend/.env` can override them.

| Variable | Purpose |
| --- | --- |
| `VITE_CLERK_PUBLISHABLE_KEY` | Google sign-in. Must match the API's `CLERK_SECRET_KEY` |
| `VITE_SUPERADMIN_URL` | Where Super Admins are sent to sign in |
| `VITE_MARKETING_ORIGIN` | Marketing site address in development (default `http://localhost:4321`) |
| `VITE_SENTRY_DSN`, `VITE_SENTRY_ENVIRONMENT` | Error tracking. Off when the DSN is empty |

The production container also needs `API_UPSTREAM` (the API's address), and `MARKETING_UPSTREAM` to route the marketing pages.
