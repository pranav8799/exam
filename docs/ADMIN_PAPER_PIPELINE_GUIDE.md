# Admin guide: from a PDF to a paper students can take

**For:** the website owner and admins who upload question papers.
**Last updated:** 21 Dec 2026.

This guide walks one paper through every step, from uploading the PDF to students taking it with
similar questions. It also explains the **activity log** (who did what to a paper, and exactly when),
the **Translations** tracker (what is translated, what is left and what it will cost), the **Logs** page
(every warning and error from everywhere) and what it means when a button is greyed out.

---

## 1. The journey at a glance

```
 1. Upload PDF ──► 2. Extraction ──► 4. Review & approve ──► 5. Publish ──► 6. Vectors ──► 7. Similar lists
   (you)           (automatic)        (you, per question)     (you)          (you, batch)    (you, batch)
                        │
                        └──► 3. Translation (you, batch, from the Translations tracker; never automatic)
```

| # | Step | Who starts it | Where in the admin | Done when |
|---|------|---------------|--------------------|-----------|
| 1 | Upload the PDF | You | **Upload & Exam Pipeline** → **Upload Paper** | The paper appears in the pipeline list |
| 2 | Extraction (questions, options, answers, solutions) | Automatic, right after upload | Same page; watch the row's status | Status shows the questions extracted, ready for review |
| 3 | Translation (Hindi, Marathi) | You, for many papers at once, after checking the cost | **Translations** → **Translate the backlog** | Paper shows **Complete** |
| 4 | Review & approve every question | You | **Question & Solution QA** | Every question is **Verified** |
| 5 | Publish the paper | You | **Question & Solution QA** → **Approve & Publish Package** | Paper shows **Published (Live)** |
| 6 | Build vectors (for search and similar questions) | You, for many papers at once | **Similar Questions** → *Search index* → **1. Vectors** | Shows **Up to date** |
| 7 | Build similar-question lists | You, for many papers at once | **Similar Questions** → *Search index* → **2. Similar lists** | Shows **Up to date** |

A paper is **ready** when steps 1, 2, 4, 5, 6 and 7 are done. Translation (step 3) doesn't hold the paper
back: until it runs, Hindi and Marathi students see the English text.

Students can take the paper after step 5. Steps 6 and 7 add the "similar questions" shown next to
each question. Until they run, a newly published question shows no similar questions.

---

## 2. Where to see where a paper stands

Open **Upload & Exam Pipeline** and click a paper's row. The panel that opens has a
**Journey to students** section:

- A banner at the top says either **Ready** or **Not finished yet**.
- One line per step, with its state and the exact date and time it was done:

| State | Meaning |
|-------|---------|
| **Done** | Finished. The time shown is when it finished. |
| **Running** | Happening right now. |
| **Part done** | Started but not finished (for example 97 of 100 questions approved). |
| **To do** | Not started yet. A **Next:** line says what to do and where. |
| **Failed** / **Stopped** | It ended without finishing. Check the activity log below it for the reason. |
| **Switched off** | Translation is disabled on the server. |

Below the journey is the paper's own **Activity log**: every event for that paper, newest first, with
date, time (to the second), step, outcome and who did it. Tick **Hide per-question reviews** to leave out
the one-line-per-question approvals.

Press **Refresh** in that section after you finish a step elsewhere.

---

## 3. Step by step

### Step 1: Upload the PDF

1. Go to **Upload & Exam Pipeline** and click **Upload Paper**.
2. Choose the paper type:
   - **Exam-wise paper**: one exam, one year (for example UPSC Prelims 2024, Set A). Fill in the exam,
     year, set and, if needed, the marking scheme.
   - **Mixed question bank**: questions from different exams and years. Each question carries its own
     source tag, such as `[MPSC Mains 2017]`.
3. Pick the PDF and submit.
4. If the same paper already exists, you're asked what to do:
   - **Overwrite**: the old paper and *all* its questions, approvals and history are deleted, then the new
     PDF is processed as a new paper. Its old activity log is kept, marked **replaced**.
   - **Skip**: nothing changes. The log records that the upload was skipped.

**Logged:** `PDF uploaded` (who, file name, paper type), then `Extraction queued` (which engine took it).
If you overwrote, the old paper gets a `Paper replaced` entry.

### Step 2: Extraction (automatic)

Extraction starts on its own. The row shows **Queued** until a worker picks it up, then shows progress.
Nothing calls an AI model in this step: the PDF is read and split into questions by rules.

- **Questions flagged for a closer look**: the extractor wasn't sure about some questions (missing option,
  no answer line and so on). They are marked in review so you check them first.
- **Missing questions**: question numbers the paper should have but that weren't found. Add them by hand
  in **Question & Solution QA** (missing questions).
- **If the server restarted mid-way**: an **Interrupted Task** alert appears at the top of
  **Upload & Exam Pipeline**. **Resume Task** runs the extraction again (when no questions were saved yet);
  **Dismiss** hides the alert.
- **If extraction failed**: read the reason in the paper's activity log. Fix the PDF if needed and upload it
  again with **Overwrite**.
- Stop, retry and restart also exist as API calls (`/pipeline/stop|retry|restart/{exam_id}`) without a button
  in the admin today. When a developer uses them, they are logged with that person's name.

**Logged:** `Extraction started` (pages, engine), then either `Extraction completed` (how many questions,
how many missing, how many flagged) or `Extraction failed` (with the error), `Extraction stopped`, or
`Extraction failed` with "time limit". **Resume Task**, and stop/retry/restart requests, are logged with
the name of the person who asked.

### Step 3: Translation (manual, from the Translations tracker)

**Nothing translates on its own.** Not after an upload, not on a schedule, not when a student opens a paper
in Hindi or Marathi (they see the English until it is translated). Translation spends Gemini credits, so it
only runs when you start it, after you have seen what it will cost. Do it once for a batch of papers, the same
way as vectors.

Open **Translations**. From top to bottom:

1. **Funnel**: papers uploaded (and how many have a PDF) → papers with questions (and how many are
   published) → questions, options and explanations → papers fully translated, partly translated, not
   started → **texts left to translate** with the estimated cost of all of it.
2. **Hindi / Marathi cards**: for each language, how many questions, options, explanations and option
   analyses are translated, out of how many.
3. **Translate the backlog**: choose
   - **Papers**: every paper with something left, or only the papers you tick in the table at the bottom;
   - **Languages**: Hindi, Marathi or both;
   - **What to translate**: everything, question & option text only (what students see while answering),
     or explanations & analyses only (shown after answering).

   The **Estimated cost** updates as you choose: a likely amount in rupees and a low–high range, the number
   of texts, characters, requests and tokens, the model and its price. The estimate uses the price list and
   how many output tokens past translations really used (it says when there wasn't enough history yet).
   The price list uses the 2027 Gemini price, so until 31 Dec 2026 the real cost is lower than the estimate.

   **Spending cap (₹)** is prefilled with the high end of the estimate. The run stops by itself once it has
   spent that much. Leave it empty for no cap.

   Click **Start translation run** and confirm. Only one run can happen at a time.
4. **Run in progress** (while a run is going): papers done out of how many, the paper being translated,
   texts added, rupees spent against the cap and the estimate, requests made and failed. **Stop run** stops
   it within a few seconds. Everything translated before the stop is kept.
5. **Spend**: what translation has cost today, in the last 7 and 30 days and in total, and how many
   requests failed in the last 24 hours.
6. **Runs**: every run with who started it, what it covered, its outcome, texts added and rupees spent next
   to the estimate. Click a run to see each paper it went through, and why one failed.
7. **By paper**: each paper's coverage per language, how many texts are left and their estimated cost.
   **Translate** on a row starts a run for that paper alone, capped at 1.5× its estimate. Tick rows to build
   a selection for **Translate the backlog**.

How a run ends:

| Outcome | Why | What to do |
|---------|-----|------------|
| **Finished** | Everything selected is translated | Nothing |
| **Finished with warnings** | Some papers failed (open the run to see which and why) | Start another run: it only does what is still left |
| **Stopped** | You pressed **Stop run**, the spending cap was reached, or the worker's 100-minute limit was reached | Start another run to continue |
| **Failed: out of credit** | Gemini said the account has no credit left. The run stops at once and **does not retry** | Add credit in Google AI Studio, then start another run |
| **Failed: API key** | Gemini rejected the key | Fix `GEMINI_API_KEY` on the API and worker services |
| **Failed: interrupted** | The API or worker restarted mid-run (no sign of life for 10 minutes) | Start another run |

Good to know:

- A run only translates what is **missing**: texts with no Hindi/Marathi version, and Hindi/Marathi texts that
  are still the English wording (a failed earlier translation). Nothing is paid for twice.
- Rejected questions and generated subject-wise tests are never translated.
- If you change a question's English text during review, its existing Hindi and Marathi texts are not redone.
- A run executes on the translation worker (`worker-translation`); if no worker is online, on the API.
- `ENABLE_TRANSLATION_PIPELINE=false` on the API switches translation off entirely: the page says so and
  nothing can be started.

**Logged:** after extraction, `Translation waiting` ("translation is manual"). When a run covers a paper:
`Translation queued` (for papers you picked), then `Translation completed` (how many texts were added,
which languages) or `Translation failed` (the reason; saved translations are kept). Each run's start and
end, with what it spent, is also on the **Logs** page.

### Step 4: Review and approve every question

Open **Question & Solution QA** and choose the paper.

- For each question, check the question, options, correct answer and solution. Fix anything wrong, then
  click **Approve & Publish**. The question becomes **Verified**.
- **Reject** a question that can't be fixed (with a reason). Rejected questions block publishing until
  you fix and approve them.
- **Verify All Questions** approves every remaining question at once. Use it only when you trust the
  source (for example a paper whose solutions you've already checked).
- Add a missing question by hand if extraction couldn't find it.

**Logged:** one line per question: `Q12 approved and published`, `Q17 rejected: <reason>`, `Q5 edited`,
`Question deleted`, `Q101 added by hand`. **Verify All Questions** logs one `All questions approved` line.
All of these are logged with your name.

### Step 5: Publish the paper

When every question is **Verified**, the button **Approve & Publish Package** appears. Click it and confirm.
The paper goes live for students.

If some questions are still pending or rejected, you see **Publish Locked (N Pending Review)** instead.

**Logged:** `Paper published` (with the number of questions). A refused attempt is logged as
`Publish refused` with the reason (how many questions aren't approved, or which question has no text or
no options).

### Step 6: Build vectors

Vectors let the site find questions by meaning. They're needed for similar questions and search.

1. Open **Similar Questions** and scroll to **Search index**.
2. Under **1. Vectors**, check the numbers: *Question embeddings to make* and *Solution embeddings to make*.
3. Click **Build vectors** and confirm. The confirmation shows the estimated Gemini usage and time.

Good to know:

- **Uploads don't start this.** Run it once after a batch of papers is published, not after every paper.
- Only new or changed texts are processed. Editing a question after this step means it is processed again
  next time.
- Only one search-index run can happen at a time. If a run stops (for example the server restarted), start
  it again: it continues where it stopped and doesn't pay twice for finished work. A run that stopped
  without finishing is closed automatically after 15 minutes; until then a new run can't start.
- It needs `GEMINI_API_KEY` on the server. The page warns you if the key is missing.

**Logged:** when the run ends, each paper whose questions it processed gets a `Vectors built` line saying
how many of its questions were done, in which run, and whether the run succeeded, finished with warnings
or failed.

### Step 7: Build similar-question lists

1. On the same page, under **2. Similar lists**, choose the ranking:
   - **Without reranker**: free, no paid API calls. This is the usual choice.
   - **With Jina reranker**: better ordering, paid. It needs `JINA_API_KEY` on the server.
2. Click **Build similar lists** and confirm.

Lists are made only for **published** questions, so publish first (step 5). Questions in the same
subject are compared with each other, so publishing one new question rebuilds that subject's lists.

**Logged:** each paper whose published questions got new lists gets a `Similar lists built` line (how many
questions, which ranking, which run).

---

## 4. What a greyed-out button means

Buttons that run a backlog job are enabled **only when there is work waiting**. A greyed-out button is the
system telling you there's nothing pending:

| Page | Button | Greyed out with this text | Enabled with this text |
|------|--------|---------------------------|------------------------|
| Similar Questions → 1. Vectors | Build vectors | **Nothing to build** and the note *"No pending work: every question and solution already has its vectors."* | **Build vectors**: some questions or solutions have no vectors yet |
| Similar Questions → 2. Similar lists | Build similar lists | **Nothing to build** and the note *"No pending work: every published question's similar list is up to date."* | **Build similar lists**: some subjects are out of date for the chosen ranking |
| Translations (per paper) | Translate | **Nothing left** | Some texts of that paper aren't translated |
| Translations → Translate the backlog | Start translation run | greyed, with *"Nothing left to translate in this selection."* | Something is left in the chosen papers, languages and parts |

A button is also greyed out while a run is in progress (**Run in progress** / *"Run #N is in progress"*), or
when the API key the job needs isn't set (or translation is switched off).

Switching the similar-lists ranking (with or without reranker) changes what counts as up to date: lists
built one way are out of date for the other, so the button may become enabled when you switch.

---

## 5. The activity log

### Where

- **One paper:** click its row in **Upload & Exam Pipeline**. The activity log is under *Journey to students*.
- **All papers:** click **Activity log** at the top of **Upload & Exam Pipeline**. You can search (paper name,
  message or person), filter by step and outcome, and **Load more** for older entries. Per-question review
  lines are hidden by default; untick **Hide per-question reviews** to see them.

### What each column means

| Column | Meaning |
|--------|---------|
| **Date & time** | When it happened, to the second, in your computer's time zone (it's stored in UTC). |
| **Paper** | The paper's name and code, and its number (`#123`). A deleted paper keeps its name here. |
| **Step** | Upload, Extraction, Translation, Review, Publish, Vectors, Similar questions or Deletion. Below it is the outcome: **Done**, **Started**, **Info**, **Attention** (finished with something to check) or **Failed**. |
| **What happened** | A plain sentence, for example "Extraction finished: 100 question(s) extracted, 2 flagged for a closer look." |
| **By** | The admin's name (and email), **System (automatic)** for background work such as extraction or a translation run working through a paper, or **Command-line script** when a developer ran a script. |

### Every event that is recorded

| Step | Event | When |
|------|-------|------|
| Upload | PDF uploaded | A PDF is accepted |
| Upload | Upload skipped | The same paper was uploaded again and you chose **Skip** |
| Extraction | Extraction queued / started | Waiting for a worker / a worker began reading the PDF |
| Extraction | Extraction completed | Questions saved; counts of extracted, missing and flagged |
| Extraction | Extraction failed / stopped | Error, time limit, or stopped |
| Extraction | Extraction resumed / retried / restarted / stop requested | Someone asked for it (**Resume Task**, or the API) |
| Translation | Translation waiting | Extraction finished; translation is manual |
| Translation | Translation queued / completed / failed | A translation run you started covered the paper; what was added |
| Review | Question approved / rejected / edited / added / deleted | One line per question |
| Review | All questions approved | **Verify All Questions** |
| Publish | Paper published / Publish refused | Publishing worked, or why it was refused |
| Vectors | Vectors built | A vectors run processed this paper's questions |
| Similar questions | Similar lists built | A lists run built lists for this paper's questions |
| Deletion | Paper deleted / Paper replaced | Deleted by hand, or removed by an **Overwrite** upload |

The log is append-only: entries are never edited or removed, and they stay after a paper is deleted.

---

## 6. The Logs page (everything, from everywhere)

**Logs** in the left menu shows one timeline of everything the platform records, newest first:

| Source | What it contains |
|--------|------------------|
| **System** | Every warning and error from the API and the workers (`api`, `worker`, `worker-translation`), and key events such as a translation run starting or ending with what it spent. Ordinary information lines, health checks and cache hits are not kept. |
| **Papers** | The paper activity log (section 5): uploads, extraction, translation, review, publishing, vectors, deletion. |
| **AI requests** | Gemini and other AI calls. Only **failed** requests are shown unless you tick **Include successful AI requests** (a translation run makes thousands). |

At the top, the last 24 hours: errors, warnings, paper failures, failed AI requests and AI spend. Click a
number to filter the list to it.

Filters, which combine:

- **Time range**: last hour, 24 hours, 7 days, 30 days, or a custom from–to.
- **Level**: all, warnings + errors, or errors only.
- **Source**: System, Papers, AI requests (any combination).
- **Section**: translation, upload & extraction, review & publish, vectors & similar, payments, login &
  security, emails & notifications, database, API, other.
- **Service**: which server wrote it (system logs only).
- **Paper id**, and **search** in messages, loggers and events.

Click a row to open it: the full message, details, the error's traceback, the task, who did it, and
**Show everything for paper #N**. **Load older entries** pages back; **Auto-refresh** reloads every 15 seconds.

The same message repeated within a minute (numbers aside) is one row marked **×N**, with when it was last
seen, so a burst of identical errors doesn't bury everything else. System entries are kept 30 days.

Examples:

- *Why did translation stop?* Section **Translation**, level **Errors**: the run's end and the Gemini errors.
- *What happened to paper 412?* Paper id **412**, all sources.
- *Is something failing right now?* Last hour, **Errors**, **Auto-refresh** on.

---

## 7. A routine that works

**For each new paper (or batch of papers):**

1. Upload the PDFs. Wait until each shows its questions extracted.
2. Review each paper in **Question & Solution QA**: fix and approve, or reject. Add any missing questions.
3. **Approve & Publish Package** for each paper.
4. Once the batch is published: **Similar Questions** → **Build vectors**, then **Build similar lists**.
5. **Translations**: check the estimate for the new papers, then **Start translation run** with a cap.
6. Open each paper's row and check the banner says **Ready**.

**Once a week:**

- On **Similar Questions**, if either button is enabled, there's a backlog (for example questions edited
  since the last run). Run it.
- On **Translations**, if texts are left, check the estimate and start a run.
- Open **Logs**, last 7 days, **Errors**: anything repeating (×N) needs a look.

---

## 8. Troubleshooting

| What you see | What it means | What to do |
|--------------|---------------|------------|
| Paper stuck on **Queued** | No worker has picked it up | Check the worker is running (see below). The upload falls back to processing on the API server if no worker is online. |
| `Extraction failed` in the log | The PDF couldn't be read, or an error occurred | Read the message in the log. Check the PDF opens and isn't password-protected, then upload it again with **Overwrite**. |
| `Extraction failed … time limit` | A very large or slow PDF | Upload it again with **Overwrite**. If it repeats, split the PDF. |
| **Interrupted Task** alert | The server restarted during extraction | **Resume Task**. |
| Many questions **missing** | Question numbering in the PDF doesn't match the expected format | Add them by hand, or fix the PDF and upload again with **Overwrite**. |
| **Publish Locked** | Some questions are pending or rejected | Approve or fix them; the button changes to **Approve & Publish Package**. |
| `Publish refused … has 0 answer options` or blank text | A question's data is incomplete | Open that question, fill it in, approve, publish again. |
| **Build vectors** run failed with a credits/quota/key message | The Gemini account or key has a problem | Fix the account or key, then start again: finished work isn't repeated. |
| A run says another run is active | Only one run at a time | Wait for it to finish. A run that died is closed after 15 minutes. |
| Published question shows no similar questions | Vectors or lists not built since it was published | Run steps 6 and 7. |
| `Translation failed` | Gemini translation error | Saved translations are kept. Start another translation run; it only does what is left. |
| Translation run **Failed: out of credit** | The Gemini account has no credit | Add credit in Google AI Studio, then start another run. No retries were spent. |
| Translation run stuck on **Queued** | No translation worker picked it up | Check `worker-translation` is running. After 10 minutes without a sign of life the run closes as interrupted; start another. |
| Hindi/Marathi students see English | That text isn't translated yet | **Translations** → start a run for that paper. |
| Something failed and you don't know where | | **Logs**, **Errors**, last 24 hours. |

---

## 9. For developers

| What | Where |
|------|-------|
| Activity log table | `exam_activity_logs` (migration `086_exam_activity_logs`; also created on API startup) |
| Model / service | `apps/backend/app/db/models/exam_activity.py`, `apps/backend/app/services/exam_activity_service.py` |
| API | `GET /api/v1/admin/exam-activity` (filters: `exam_id`, `stage`, `status`, `q`, `hide_question_events`, `limit`, `offset`) and `GET /api/v1/admin/exam-activity/exams/{exam_id}` (journey + log). Needs the *Upload & Exam Pipeline* or *Question & Solution QA* admin section. |
| UI | `apps/frontend/src/components/admin/PaperActivityLog.tsx` (used by `UploadReviewView.tsx`) |
| Scripts (same runs as the buttons, logged as "Command-line script") | `python -m app.scripts.backfill_question_embeddings` (vectors), `python -m app.scripts.build_similar_lists [--reranker]` (lists) |
| Translation runs | Table `translation_runs` (migration `087_translation_runs_and_app_logs`; also created on API startup). Service `app/services/translation_backfill_service.py` (tracker, estimate, `TranslationRunner`). Celery task `translation_run_task` (translation queue), else an asyncio task in the API. |
| Translation API | `GET /api/v1/admin/translations` (tracker), `POST …/estimate`, `POST …/runs` (`exam_ids`, `languages`, `parts`, `budget_inr`; 409 while a run is active), `POST …/runs/{id}/stop`, `GET …/runs`, `GET …/runs/{id}`. Needs the *Translations* admin section. |
| Translation UI | `apps/frontend/src/components/admin/views/TranslationsView.tsx` |
| Out of credit / bad key | `GeminiApiTranslationService` raises `TranslationAborted` on HTTP 402 or a billing/invalid-key response and sends nothing more; `should_stop` (Stop button, cap) is checked before each request. |
| Central log | Table `app_logs` (migration 087). Writer: `app/services/app_log_service.py` (handler on the root logger, background thread, repeats folded per minute, 30-day cleanup); installed on API startup and in each Celery worker process. Key events: `log_event(event, message, category=…)`. Off under pytest/SQLite or with `APP_LOGS_ENABLED=false`. `RAILWAY_SERVICE_NAME` names the service. |
| Logs API / UI | `GET /api/v1/admin/logs` (`sources`, `level`, `category`, `service`, `q`, `exam_id`, `since`, `until`, `before`, `ai_success`, `limit`), `GET /api/v1/admin/logs/summary`. Needs the new *Logs* admin section. UI `apps/frontend/src/components/admin/views/LogsView.tsx`. |
| Pipeline internals | [INGESTION_PIPELINE_CURRENT.md](INGESTION_PIPELINE_CURRENT.md), [INGESTION_PIPELINE_CHANGES.md](INGESTION_PIPELINE_CHANGES.md), [SIMILAR_QUESTIONS.md](SIMILAR_QUESTIONS.md) |

Writing a log entry never blocks or fails the action it records: errors are only written to the server log.
Entries for the older upload endpoints (`POST /pipeline/upload-question-paper`, `POST /admin/upload-question-paper`),
which the admin UI doesn't use, aren't recorded.
