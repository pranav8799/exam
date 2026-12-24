# SEO Plan: Question Pages on the Astro Site

**Date:** 2026-12-23
**Status:** plan only, no code changed yet
**Supersedes:** Part A of [SEO_IMPLEMENTATION_PLAN.md](SEO_IMPLEMENTATION_PLAN.md), which was written for the
React SPA. The marketing site is now Astro (`apps/marketing`) and renders HTML on the server, so that plan's
prerender container, `react-helmet-async` and SPA routes are no longer needed. Part B of that doc (keywords,
off-page work, measurement) still applies.

---

## 1. Goal and what to expect

When someone searches a PYQ (often by pasting part of the question), Google should find an ExamPlanner page
that has that exact question, the answer, a good explanation and similar PYQs, and should rank it high.

**What we control:** that a page exists for every question, that Google can read it, and that it is more
useful than the other results.
**What we don't control:** the final position. Google decides that.

**Realistic targets:**
- **Exact or near-exact question searches** (long-tail): top 3 is achievable once pages are indexed, because
  few pages contain that exact text and most competitors have weak explanations.
- **Topic and year searches** ("UPSC prelims 2023 questions with answers", "fundamental rights PYQ"): first
  page is possible after a few months, with hub pages and some backlinks.
- **Broad searches** ("UPSC polity MCQ"): long term. Testbook, Adda247, Drishti and ClearIAS are strong there.
- A new site usually takes **3–6 months** to settle in the rankings.

**Similar questions:** Google already matches searches that are worded differently from the page
(semantic search). We don't need to build that matching ourselves. Our part is to have the full question
text in the HTML. Our own similar-questions block on each page then links related PYQs together, which helps
Google and users find them.

---

## 2. What already exists (2026-12-23)

| Piece | Where | State |
|---|---|---|
| Server-rendered pages (`output: 'static'`, `prerender = false` per page, Node adapter) | `apps/marketing/astro.config.mjs` | ✅ |
| Title, description, canonical, OG/Twitter tags, JSON-LD, GSC token, GA4 | `apps/marketing/src/layouts/BaseLayout.astro` | ✅ |
| `breadcrumbLd()`, `organizationLd`, `websiteLd` | `apps/marketing/src/lib/jsonld.ts` | ✅ |
| `slugify()` and `/{id}-{slug}` URLs with a 301 to the canonical slug | `src/lib/site.ts`, `src/pages/current-affairs/[ref].astro` | ✅ (pattern to reuse) |
| Server-side API client with a 5-minute in-process cache | `src/lib/api.ts` | ✅ |
| Sitemap index + pages + current affairs | `src/pages/sitemap-*.xml.ts` | ✅ |
| `robots.txt` (app paths and `/guest-exam` blocked) | `apps/marketing/public/robots.txt` | ✅ |
| Exam PYQ hub `/practice/{exam}`: years, subjects, top 30 topics | `src/pages/practice/[slug].astro` + `GET /public/exams/{code}/pyq-analysis` | ✅, but every link goes to `/guest-exam?...`, which is not indexable |
| Question data: text, options, correct option, explanation, passage, assets, translations | `apps/backend/app/db/models/question.py`, `explanation.py`, `passage.py` | ✅ |
| Precomputed similar lists for published questions | `question_similarity_lists` table, `GET /questions/{id}/similar` | ✅ (see [SIMILAR_QUESTIONS.md](SIMILAR_QUESTIONS.md)) |
| nginx sends `/practice/`, `/exams`, `/current-affairs`, `/sitemap*.xml` to Astro | `deploy/nginx/examplanner.in.conf` | ✅ |

**The gap:** no single question has its own URL. Nothing exists for a search to land on.

**Solutions are already free for guests** (the guest exam shows them), so showing the answer and explanation
on public pages doesn't take anything away from the paid plans. Paid plans keep full mocks, analytics, the
planner and the full current affairs articles.

---

## 3. Decisions

| # | Decision | Why |
|---|---|---|
| D1 | Answer and explanation are **public and in the HTML** (inside a "Show answer" `<details>`) | Google ranks only text it can read. Pages without the answer don't rank for "answer" searches, and users bounce. |
| D2 | Only **indexable** questions go in the sitemap and get `index`. All others render with `noindex, follow` | Thousands of thin pages can pull the whole site down. Rule in §4.3. |
| D3 | Question URL: **`/questions/{id}-{slug}`** | `/pyq` is already an SPA route (logged-in). A flat URL stays the same when a question's topic or year tags are corrected. Context (exam, year, topic) goes in the breadcrumbs, which Google shows in place of the URL. |
| D4 | Hub URLs under the existing **`/practice/{exam}/...`** | Already routed to Astro, and already linked from the exam cards. |
| D5 | **English first.** Hindi pages come later, only for questions with a complete Hindi translation | Translation is run manually by an admin (no automatic translation), so many questions have no Hindi text. No pages for missing translations. |
| D6 | **Rate limits and caching** on the new public pages | Public answers make the bank easy to scrape. Accepted as a trade-off, kept within limits. |
| D7 | No `QAPage` markup. Use **`Quiz`** (practice problems) + `BreadcrumbList` | `QAPage` is for forums with user-submitted answers. Misusing it can lead to a manual action. |

---

## 4. Backend (FastAPI)

New router **`apps/backend/app/routers/public_questions.py`**, prefix `/public/questions`, no auth,
mounted next to `public_exams.router` in `app/fastapi_server.py`. All endpoints return **published questions
only**, with `Cache-Control: public, max-age=600`, and the same "real papers only" filter as
`public_exams.py`: published exam, active exam type, no `DYN_*` codes, no mixed banks.

### 4.1 `GET /public/questions/{id}`: everything one page needs, in one call

```jsonc
{
  "id": 1234,
  "updated_at": "…",                  // max(question.updated_at, explanation.updated_at)
  "indexable": true,                  // rule in §4.3
  "exam":   { "name": "UPSC CSE", "code": "upsccse", "slug": "upsc-cse" },
  "paper":  { "id": 19, "name": "GS Paper I", "year": 2023, "question_number": 42, "paper_set": "SET_A" },
  "subject": "Polity", "topic": "Fundamental Rights", "subtopic": "Article 21",
  "difficulty": "MEDIUM",
  "question_text": "Consider the following statements …",   // English
  "passage_text": null,
  "options": [{ "label": "A", "text": "…", "is_correct": false }, …],
  "assets": [{ "id": 7, "type": "DIAGRAM", "caption": "…", "table_markdown": null }],
  "explanation": { "core_concept": "…", "detailed_solution": "…", "common_mistake": "…", "key_takeaways": ["…"] },
  "languages": ["ENGLISH", "HINDI"],  // complete translations (used in Phase 3)
  "similar": [{ "id": 88, "text": "first 160 chars…", "exam": "UPSC CSE", "year": 2019 }],  // ≤ 8
  "asked_in_years": [2016, 2019, 2023],   // same theme asked in other years, from similar lists with other_years_only
  "prev_id": 1233, "next_id": 1235        // neighbours in the same paper, for crawl paths
}
```

- **Similar questions come from the stored list only** (`question_similarity_lists`). If a question has no
  list yet, return `[]`. No live search on public pages: crawlers would trigger thousands of searches
  (and Jina calls if the reranker is ever turned on).
- Reuse the existing loaders where possible: `_explanation_in_language()` and the option/explanation join in
  `routers/questions.py`, and `load_question_knowledge`. Don't copy the query logic.
- Subject/topic: same `coalesce(QuestionHierarchyLink…, Subtopic…)` path as `exam_pyq_analysis`.
- Slugs (`exam.slug`): the exam slug is the marketing content-collection id (`upsc-cse`). Map `exam_types.type`
  to it with the `examCode` in the exam markdown files. The marketing side builds the map, so the backend
  only returns `code`.

### 4.2 `GET /public/questions?exam={code}&year=&subject=&topic=&page=&size=`: cards for hub pages

Returns `{items: [{id, text (first 200 chars), year, paper_name, question_number, indexable}], total, page, size}`,
ordered by paper and question number for year pages, and by year (newest first) for topic pages. `size` ≤ 100.

### 4.3 The "indexable" rule (one function, used by every endpoint)

A question is indexable when **all** of these hold:
1. `status = PUBLISHED`, `is_complete = true`, `requires_human_review = false`
2. It has exactly one correct option (or a valid answer for its `question_type`)
3. It has an English explanation whose `detailed_solution` is at least **300 characters** (tunable constant)
4. It has a subject (questions without one get no similar list and no hub, so the page would be an orphan)

Put it in `app/services/public_questions.py` as an SQL condition, so the sitemap query and the detail endpoint
can't disagree.

### 4.4 `GET /public/questions/sitemap?page=1`: ids for the sitemap

Returns `{items: [{id, text_for_slug, updated_at}], total, page, size: 10000}` for indexable questions only,
ordered by id. The slug is built on the Astro side with the same `slugify()` as the page, so they can't
drift apart.

### 4.5 `GET /public/exams/{code}/taxonomy`: all subjects and topics

`pyq-analysis` returns only the top 30 topics. Hub pages need all of them:
`{subjects: [{name, questions, topics: [{name, questions, years: [..]}]}]}`, counting **indexable**
questions only (so we never link to an empty or `noindex` hub).

### 4.6 Tests (`apps/backend/tests/test_public_questions.py`)

- Unpublished, missing or non-numeric id → 404. Staff get no exemption on public endpoints.
- The indexable flag matches §4.3 for each failing condition.
- `DYN_*` and mixed-bank questions are excluded from list, sitemap and taxonomy.
- `similar` reads only the stored list. The test must fail if live search is called.
- The sitemap returns only indexable ids, and its total matches the taxonomy totals.

---

## 5. Marketing site (Astro)

### 5.1 Question page: `src/pages/questions/[ref].astro`

Same structure as `current-affairs/[ref].astro`:
- Parse the id from `{id}-{slug}`; 404 if missing; 503 + `Retry-After` if the API is down; **301 to the
  canonical slug** if the URL slug is stale.
- `Cache-Control: public, max-age=3600`.
- `noindex` from `!question.indexable` (BaseLayout already supports `noindex`).

**Page content, top to bottom:**
1. Breadcrumbs: Home › {Exam} › {Year} › {Subject} › {Topic}, each linking to its hub.
2. Label line: `UPSC CSE · 2023 · GS Paper I · Q42 · Polity › Fundamental Rights`.
3. **`<h1>` = the full question text.** Keep line breaks for statement lists (`1.`, `2.`, `3.`). Render
   passage text above it if present. Render with `marked` (already a dependency) for tables and lists.
4. Options as a list. A small inline `<script>` (no React island) lets a visitor tap an option: the page
   marks it right or wrong and opens the answer. With JavaScript off, the `<details>` still works.
5. `<details>` **Answer & explanation**: correct option, core concept, detailed solution, common mistake,
   key takeaways. This is the unique content, so always render it in full.
6. **"Asked in other years"** line built from `asked_in_years`, when not empty.
7. **Similar PYQs**: up to 8 links to other `/questions/...` pages.
8. CTA: "Practise more {Topic} questions free" → existing `/guest-exam?...` link, plus prev/next question
   in this paper.

**Head:**
- `title`: `{stem} | {Exam} {Year} PYQ with Explanation` (BaseLayout appends `| ExamPlanner`), ~60 chars.
- `description`: first ~110 chars of the question + "Answer and detailed explanation.", ≤ 160 chars.
- JSON-LD: `breadcrumbLd(crumbs)` + a `Quiz` object (`about` = topic, `educationalLevel` = exam,
  `hasPart` = one `Question` with `eduQuestionType: "Multiple choice"`, `text`, `suggestedAnswer` options
  and `acceptedAnswer` with the explanation). Add a `questionLd()` helper to `src/lib/jsonld.ts`.

**Titles and slugs, `stemForTitle()` in `src/lib/site.ts`:** many UPSC questions start the same way
("Consider the following statements:", "With reference to …, consider the following", "Which of the following
…"). For the **title and slug only**, drop these lead-ins, then cut at a word boundary. Example: "With
reference to the Indian Constitution, consider the following statements …" → slug
`indian-constitution-following-statements-…`, title "Indian Constitution: consider the following …".
The `<h1>` keeps the full text unchanged.

**Images:** render `question_assets` images through the existing `/api/v1/questions/assets/{id}/image`, with
`loading="lazy"`, width/height and `alt` = caption (or "Diagram for question 42"). If a question depends on
an image and has no caption or text equivalent, Google can't read it. Those pages are still useful, but an
admin should add captions to them later (a report in Phase 4).

### 5.2 Hub pages under `/practice/{exam}/`

Move `src/pages/practice/[slug].astro` → `src/pages/practice/[slug]/index.astro` (same URL, same page), and
add `src/pages/practice/[slug]/[...rest].astro`, which branches on the path:

| URL | Page | Targets searches like |
|---|---|---|
| `/practice/upsc-cse/2023` | Year page: every paper of that year, questions listed in order, each linking to its page | "UPSC prelims 2023 question paper with answers" |
| `/practice/upsc-cse/polity` | Subject page: topics with counts and years asked | "UPSC polity PYQ" |
| `/practice/upsc-cse/polity/fundamental-rights` | Topic page: intro paragraph, questions newest first (50 per page) | "fundamental rights UPSC previous year questions" |

- A first segment of 4 digits is a year; anything else is a subject slug. Subject and topic slugs are matched
  against `slugify(name)` from the taxonomy (§4.5). No match → 404. If two names give the same slug, the one
  with more questions wins, and the build logs a warning.
- Pagination: `?page=2` with its own canonical (not pointing to page 1), and plain `<a>` prev/next links.
- **Topic intro text** (100–150 words, written by a person) lives in a new content collection
  `src/content/topics/{exam}/{subject}--{topic}.md`. Without an intro, the topic page still renders but is
  `noindex, follow` until someone writes one. Start with the top 30 topics per exam from `pyq-analysis`.
- On the existing `/practice/{exam}` page, link year rows, subject rows and topic rows to these hubs.
  Keep the "Practise free" guest-exam buttons next to them.

### 5.3 API client (`src/lib/api.ts`)

Add `question(id)`, `questions(filters)`, `questionSitemap(page)`, `examTaxonomy(code)`.
**Cap the in-process cache:** `Map` is unbounded today. With thousands of question pages it would grow
without limit. Add a size cap (e.g. 2,000 entries, oldest dropped first) to `cached()`.

### 5.4 Sitemaps

- `src/pages/sitemap-questions-[page].xml.ts`: one file per 10,000 indexable questions, with
  `<lastmod>` = `updated_at`.
- `src/pages/sitemap-practice.xml.ts`: year, subject and topic hubs that are indexable.
- `sitemap-index.xml.ts`: add both. The number of question files comes from `total` in §4.4.
- **nginx regex fix:** `^/sitemap[a-z-]*\.xml$` doesn't match digits, so `sitemap-questions-1.xml` would go to
  the SPA. Change it to `^/sitemap[a-z0-9-]*\.xml$`.

### 5.5 Links into the new pages

Home → exams → `/practice/{exam}` → year/subject/topic hubs → questions → similar questions and prev/next.
Every question page should be reachable within 4 clicks of the home page through plain `<a>` links,
not only from the sitemap.

---

## 6. nginx (`deploy/nginx/examplanner.in.conf`)

1. `location ^~ /questions/ { proxy_pass http://examplanner_marketing; }`. The SPA has no `/questions` route
   and the API lives under `/api/v1/questions`, so nothing clashes.
2. Sitemap regex fix (§5.4).
3. Rate limit on `/questions/` and `/practice/`: `limit_req_zone $binary_remote_addr zone=seo:10m rate=10r/s;`
   with `limit_req zone=seo burst=40 nodelay;`. Googlebot crawls from many IPs, so this doesn't slow it down,
   while a single scraper is capped.
4. Optional: an nginx `proxy_cache` (10 minutes) for these two paths. That way crawl bursts don't reach
   Node or the API at all.

`robots.txt` needs no change: `/questions/` and `/practice/` are already allowed.

---

## 7. Hindi pages (Phase 3)

- URL `/hi/questions/{id}-{slug}`. The slug stays the **English** one (`slugify()` drops Devanagari, and an
  ASCII URL is easier to share). The page has `lang="hi-IN"`.
- A Hindi page exists only when the question text, all options and the explanation have Hindi rows
  (`QuestionTranslation`, `OptionTranslation`, `QuestionExplanation.language = HINDI`).
- Both versions get `<link rel="alternate" hreflang="en-IN">`, `hreflang="hi-IN"` and `x-default` (English).
  BaseLayout needs an `alternates` prop for this.
- Separate `sitemap-questions-hi-[page].xml`.
- Hindi searches have far less competition, so this can bring traffic faster than English for UPPCS and
  other Hindi-medium exams.

---

## 8. Launch and measurement

1. **Google Search Console:** verify the domain property (DNS TXT record; `PUBLIC_GSC_TOKEN` is already
   supported for the meta-tag method), submit `https://examplanner.in/sitemap-index.xml`, and run URL
   Inspection → Live Test on 5 sample question pages.
2. **Bing Webmaster Tools:** import from Search Console. Optionally ping **IndexNow** when an admin publishes
   or edits a question (Bing and Yandex pick up changes in minutes).
3. **Check before submitting:** Rich Results Test on a question page (Quiz + Breadcrumb valid), PageSpeed
   Insights (mobile LCP < 2.5 s), and `curl -A Googlebot` on a question URL to confirm the answer text is in
   the HTML.
4. **Watch weekly:** Search Console → Pages (indexed vs "Crawled – currently not indexed"), and
   Performance filtered to `/questions/` (impressions, average position, CTR).
5. **GA4 events:** `question_answer_revealed`, `question_option_selected`, `question_cta_click`, and
   signups with organic landing pages. The business metric is organic visitors who sign up, not traffic alone.
6. If many pages sit in "Crawled – currently not indexed", the explanations are probably too thin. Raise the
   §4.3 length threshold, or improve explanations for those topics first, before adding more pages.

**Off-page work (from the old plan, Part B4):** helpful answers on r/UPSC and Quora that link to specific
question or topic pages, and links from Telegram/YouTube prep creators. A few good links to hub pages help
every question page under them.

---

## 9. Phases

| Phase | Scope | Effort | Done when |
|---|---|---|---|
| **1. Question pages** | §4.1, §4.3, §4.4, §4.6 backend; §5.1, §5.3, §5.4 question sitemap; §6 items 1–3; link topic rows on `/practice/{exam}` to the first questions | ~1–1.5 weeks | Any indexable question opens at `/questions/{id}-{slug}` without login, with answer + explanation in the HTML, and appears in the sitemap |
| **2. Hubs and links** | §4.2, §4.5; §5.2 year/subject/topic pages; `sitemap-practice.xml`; intros for the top 30 topics per exam | ~1–1.5 weeks + writing time | Every question is reachable within 4 clicks from home |
| **3. Hindi** | §7 | ~1 week | Hindi pages with hreflang for fully translated questions |
| **4. Launch and polish** | §8 steps 1–5, IndexNow, image-caption report for admins, optional nginx cache | ~3–4 days, then weekly checks | Sitemap submitted; indexing tracked weekly |

Phase 1 alone gets most of the value: it creates the pages that searches land on. Ship it first.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| Same question text exists on other sites → "duplicate" | The explanation, "asked in other years" and similar PYQs are unique to us. Index only questions with a real explanation (§4.3). |
| AI-written explanations seen as scaled low-value content | Index only questions that passed review (`requires_human_review = false`). Improve weak topics first. Don't publish pages for questions without explanations. |
| Scraping of the full bank | nginx rate limit + cache (§6). Accepted trade-off (D6). |
| Crawl bursts load the API | One API call per page, Astro TTL cache, `Cache-Control`, optional nginx cache, similar lists read from storage only. |
| Question tags corrected after indexing | The URL has only id + slug; breadcrumbs update on the next crawl; a stale slug 301s to the new one. |
| Image-only questions unreadable to Google | Alt text from captions; admin report to fill missing captions (Phase 4). |
