# Marketing site: suggestions for review (1 Dec 2026)

Tick what you want built and send it back. Nothing in sections 2–5 is implemented yet.

**Done in this round:** an **Exams We Cover** section on the home page and the Exams page, with live paper and question counts from the database; new exam pages for **UPPCS, UPSC EPFO and UPSC CAPF (AC)**; **Subscribe** buttons on the pricing page that lead to Cashfree checkout in the app.

---

## 1. Fix first: claims the site makes that the data doesn't support

These are on the live home page today. Visitors (and Google) take them at face value, so they should match the product.

| Where | What it says | What's true today | Suggested fix |
|---|---|---|---|
| Features section, Workflow section | "10,000+ PYQs", "Complete bank from 2000–2026" | **2,040** published questions; papers from 1979–2024 across 5 exams | Show the live total (the new Exams section already does) or say "2,000+" |
| Stats section | "100,000+ Questions in Bank" | 2,040 | Use the live count |
| Home page meta description, UPSC page | "25+ years of previous year questions" | UPSC CSE has 9 papers (1980–2024, not continuous) | "Previous year papers from 1980 to 2024" |
| Testimonials (fallback list) | Quotes mentioning "10,000+ questions"; photos `/reviewer_priya.png`, `/reviewer_rohit.png` | The photos don't exist (404) and the quotes don't look like real reviews | Show only approved testimonials from the admin panel; hide the section when there are none |
| Pricing | Plans are named "yearly" and "monthly" (lowercase) | — | Rename in Admin → Plans, e.g. "Pro Yearly" |
| In-app billing toggle | "SAVE 50%" on the annual plan | Yearly ₹200 vs monthly ₹9.99 × 12 = ₹119.88, so yearly costs **more** | Check the plan prices (₹9.99 looks like a test price) and only show a saving that's real |

---

## 2. Payments: what's needed to go live

Subscribe now works end to end in **Cashfree test mode** once keys are added. To take real payments:

1. In the Cashfree dashboard (Test mode), copy the **App ID** and **Secret key** into the backend `.env` as `CASHFREE_APP_ID` and `CASHFREE_SECRET_KEY`, keep `CASHFREE_ENV=sandbox`, restart the backend, and try a test payment.
2. Set `CASHFREE_WEBHOOK_URL=https://examplanner.in/api/v1/payments/cashfree/webhook` and add the same URL in Cashfree → Webhooks, so payments are confirmed even if the student closes the tab before returning.
3. When Cashfree approves the live account: swap in the **live** keys and set `CASHFREE_ENV=production`.
4. Review the refund policy and terms pages (they're marked as drafts) before going live; payment gateways check them.

Optional next steps: ☐ GST invoice emailed after payment ☐ discount / coupon codes at checkout (the database already has discount offers) ☐ auto-renewing subscriptions (Cashfree Subscriptions) instead of one-time payments.

---

## 3. New pages and sections

| # | Idea | Why it helps |
|---|---|---|
| M1 | **Public PYQ pages** – one page per question with answer and explanation, grouped by exam / year / subject | The biggest SEO gain: students search for exact PYQ text. Each page ends with "Practise this paper free". |
| M2 | **Year-wise paper pages** – e.g. "UPSC CSE 2023 Prelims GS Paper I: all 100 questions" | Matches how students search ("UPSC 2023 prelims paper"). |
| M3 | **"Try 10 questions free" box on the home page** | Visitors use the product before signing up. The guest exam already exists. |
| M4 | **Exam calendar** – upcoming exam dates and notification dates per exam | A reason to come back and bookmark the site. |
| M5 | **Comparison page** – "ExamPlanner vs coaching test series" | Answers the "why pay?" question. |
| M6 | **Blog / strategy articles** – topic trend analyses from the PYQ data (e.g. "Polity in UPSC Prelims, 2013–2024") | Ranks for strategy searches and shows the analysis the app does. |
| M7 | **FAQ page** for the whole site (account, payments, refunds, data) | Cuts support emails and helps payment-gateway approval. |
| M8 | **Hindi and Marathi versions** of the home and exam pages | Many State PSC students search in their language. |

## 4. Trust and conversion

| # | Idea | Why it helps |
|---|---|---|
| T1 | **Live numbers strip** – questions, papers, exams, students practising today (real counts) | Credible proof instead of round numbers. |
| T2 | **Sample report screenshot** on the home page | Shows what Pro unlocks (the post-test analysis). |
| T3 | **Money-back line next to Subscribe** (only if the refund policy allows it) | Lowers the risk of the first payment. |
| T4 | **Plan comparison table** on the pricing page (Free vs Pro, row by row) | Easier to see what Pro adds. |
| T5 | **WhatsApp / Telegram community link** | Where Indian exam aspirants already gather. |

## 5. Technical

| # | Idea | Why it helps |
|---|---|---|
| X1 | **Sitemap for exam pages and future PYQ pages** | Faster indexing. |
| X2 | **Open Graph images per exam page** | Better link previews when shared on WhatsApp. |
| X3 | **Analytics with consent** (page views, Subscribe clicks) | Know which pages bring paying students. |
| X4 | **Fix the server-render warning** in the hero (`useLayoutEffect` on the server) | Cleaner logs; avoids a layout flash on first load. |

---

## Your decisions

- Section 1 fixes: ☐ fix all ☐ only some (say which)
- Payments: ☐ I've added test keys, test it with me ☐ later
- New pages / trust / technical (write the codes, e.g. M1, M3, T1):
