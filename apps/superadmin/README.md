# ExamPlanner Super Admin

Separate React 18 and Vite app for Super Admins (superadmin.examplanner.in): staff accounts, plans, discounts, subscriptions and revenue. Sign-in needs a password and an authenticator app code.

## Run

From the repo root, with the API running on port 8000:

```bash
npm install
npm run dev --workspace apps/superadmin      # http://localhost:3001
npm run build --workspace apps/superadmin    # type-check and build
```

Set `API_PROXY_TARGET` to use an API at another address. In production, nginx proxies `/api` to `API_UPSTREAM`.

To create the first Super Admin, see the [main README](../../readme.md#3-run-the-apps). More on staff accounts: [docs/SUPERADMIN_APP_AND_STAFF_ONBOARDING.md](../../docs/SUPERADMIN_APP_AND_STAFF_ONBOARDING.md).
