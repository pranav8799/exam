# Admin guide: from a PDF to a paper students can take

**For:** the website owner and admins who upload question papers.
**Last updated:** 28 Dec 2026.

This guide walks one paper through every step, from uploading the PDF to students taking it with
similar questions. It also explains the **activity log** (who did what to a paper, and exactly when),
the **Logs** page (every warning and error from everywhere) and what it means when a button is greyed out.

---

## 1. The journey at a glance

```
 1. Upload PDF ──► 2. Extraction ──► 4. Review & approve ──► 5. Publish ──► 6. Vectors ──► 7. Similar lists
   (you)           (automatic)        (you, per question)     (you)          (you, batch)    (you, batch)
                        │
                        └──► 3. Hindi and Marathi (you, by uploading their PDFs)
```

| # | Step | Who starts it | Where in the admin | Done when |
|---|------|---------------|--------------------|-----------|
| 1 | Upload the PDF | You | **Upload & Exam Pipeline** → **Upload Paper** | The paper appears in the pipeline list |
| 2 | Extraction (questions, options, answers, solutions) | Automatic, right after upload | Same page; watch the row's status | Status shows the questions extracted, ready for review |
| 3 | Hindi and Marathi | You, by uploading their PDFs | **Upload Paper** form, or the paper's page in **Question & Solution QA** | Every question has its text in both languages |
| 4 | Review & approve every question | You | **Question & Solution QA** | Every question is **Verified** |
| 5 | Publish the paper | You | **Question & Solution QA** → **Approve & Publish Package** | Paper shows **Published (Live)** |
| 6 | Build vectors (for search and similar questions) | You, for many papers at once | **Similar Questions** → *Search index* → **1. Vectors** | Shows **Up to date** |
| 7 | Build similar-question lists | You, for many papers at once | **Similar Questions** → *Search index* → **2. Similar lists** | Shows **Up to date** |

A paper is **ready** when steps 1, 2, 4, 5, 6 and 7 are done. Hindi and Marathi (step 3) doesn't hold the paper
back: until their PDFs are added, Hindi and Marathi students see the English text.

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

### Step 3: Hindi and Marathi (from their own PDFs)

The site doesn't translate anything itself. You make the Hindi and Marathi versions of the paper as PDFs
with the same questions, numbers and option letters as the English one, and upload them. Text you haven't
added shows in English.

- Add them **on the upload form together with the English PDF**: they wait for its extraction, then import
  by themselves. Or add them later from the paper's page in **Question & Solution QA**.
- Each PDF is matched to the English questions by question number and option letter, and checked against
  them. The paper's page shows how many questions got their text and lists the ones **to check**.
- A table that runs over a page break is one table, also when only one row is left for the next page. This works in all three languages.
- Tables drawn with lines (match the list) stay tables, as in English. If one is lost, the question is listed
  **to check**.
- **Replace PDF** reads a corrected PDF and overwrites the language's text.

**Logged:** `Language pdf uploaded`, then `Language pdf imported` (how many questions, what to check) or
`Language pdf failed` (the reason; nothing was changed).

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

A button is also greyed out while a run is in progress (**Run in progress** / *"Run #N is in progress"*), or
when the API key the job needs isn't set.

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
| **Step** | Upload, Extraction, Hindi and Marathi, Review, Publish, Vectors, Similar questions or Deletion. Below it is the outcome: **Done**, **Started**, **Info**, **Attention** (finished with something to check) or **Failed**. |
| **What happened** | A plain sentence, for example "Extraction finished: 100 question(s) extracted, 2 flagged for a closer look." |
| **By** | The admin's name (and email), **System (automatic)** for background work such as extraction, or **Command-line script** when a developer ran a script. |

### Every event that is recorded

| Step | Event | When |
|------|-------|------|
| Upload | PDF uploaded | A PDF is accepted |
| Upload | Upload skipped | The same paper was uploaded again and you chose **Skip** |
| Extraction | Extraction queued / started | Waiting for a worker / a worker began reading the PDF |
| Extraction | Extraction completed | Questions saved; counts of extracted, missing and flagged |
| Extraction | Extraction failed / stopped | Error, time limit, or stopped |
| Extraction | Extraction resumed / retried / restarted / stop requested | Someone asked for it (**Resume Task**, or the API) |
| Hindi and Marathi | Language pdf uploaded / imported / failed | You added a Hindi or Marathi PDF; how many questions got text and what to check |
| Hindi and Marathi | Translation waiting / queued / completed / failed | Older papers only: from the paid AI translation, removed in Dec 2026 |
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
| **System** | Every warning and error from the API and the workers (`api`, `worker`, `worker-translation`), and key events. Ordinary information lines, health checks and cache hits are not kept. |
| **Papers** | The paper activity log (section 5): uploads, extraction, Hindi and Marathi, review, publishing, vectors, deletion. |
| **AI requests** | History only: calls made by the AI translation, tagging and report summaries, all removed in Dec 2026. Only **failed** requests are shown unless you tick **Include successful AI requests**. |

At the top, the last 24 hours: errors, warnings, paper failures, failed AI requests and AI spend. Click a
number to filter the list to it.

Filters, which combine:

- **Time range**: last hour, 24 hours, 7 days, 30 days, or a custom from–to.
- **Level**: all, warnings + errors, or errors only.
- **Source**: System, Papers, AI requests (any combination).
- **Section**: Hindi and Marathi, upload & extraction, review & publish, vectors & similar, payments, login &
  security, emails & notifications, database, API, other.
- **Service**: which server wrote it (system logs only).
- **Paper id**, and **search** in messages, loggers and events.

Click a row to open it: the full message, details, the error's traceback, the task, who did it, and
**Show everything for paper #N**. **Load older entries** pages back; **Auto-refresh** reloads every 15 seconds.

The same message repeated within a minute (numbers aside) is one row marked **×N**, with when it was last
seen, so a burst of identical errors doesn't bury everything else. System entries are kept 30 days.

Examples:

- *Why did a Hindi PDF fail?* Source **Papers**, section **Hindi and Marathi**, level **Errors**.
- *What happened to paper 412?* Paper id **412**, all sources.
- *Is something failing right now?* Last hour, **Errors**, **Auto-refresh** on.

---

## 7. A routine that works

**For each new paper (or batch of papers):**

1. Upload the PDFs (English, and Hindi and Marathi if you have them). Wait until each shows its questions extracted.
2. Review each paper in **Question & Solution QA**: fix and approve, or reject. Add any missing questions.
3. **Approve & Publish Package** for each paper.
4. Once the batch is published: **Similar Questions** → **Build vectors**, then **Build similar lists**.
5. Open each paper's row and check the banner says **Ready**.

**Once a week:**

- On **Similar Questions**, if either button is enabled, there's a backlog (for example questions edited
  since the last run). Run it.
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
| `Language pdf failed` | The Hindi or Marathi PDF couldn't be matched to the English questions | Read the message, fix the PDF, upload it again. |
| Hindi/Marathi students see English | That text wasn't added | Upload the paper's Hindi or Marathi PDF, or type the text in review. |
| A table shows as plain lines in Hindi or Marathi | The paper was imported before 29 Dec 2026, or the PDF's table has no lines | A developer runs the table repair (section 9); it keeps corrections made in review. Or upload the PDF again, which overwrites them. |
| The last row of a table shows as plain text below it | The paper was imported before 31 Dec 2026 and that row was printed on the next page of the PDF | The same table repair, or correct the question in review (edit the question in that language). |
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
| Hindi/Marathi import | `app/services/language_pdf_service.py`, `app/pipeline/language_paper.py`; Celery task `import_language_pdf_task` (extraction queue). The old `translation_runs` table is history only. |
| Hindi/Marathi table repair | `python -m app.scripts.repair_language_tables` shows which questions would change; add `--apply` to save, `--exam-id N` for one paper. Rewrites a question only when it differs from its PDF in layout alone. |
| Central log | Table `app_logs` (migration 087). Writer: `app/services/app_log_service.py` (handler on the root logger, background thread, repeats folded per minute, 30-day cleanup); installed on API startup and in each Celery worker process. Key events: `log_event(event, message, category=…)`. Off under pytest/SQLite or with `APP_LOGS_ENABLED=false`. `RAILWAY_SERVICE_NAME` names the service. |
| Logs API / UI | `GET /api/v1/admin/logs` (`sources`, `level`, `category`, `service`, `q`, `exam_id`, `since`, `until`, `before`, `ai_success`, `limit`), `GET /api/v1/admin/logs/summary`. Needs the new *Logs* admin section. UI `apps/frontend/src/components/admin/views/LogsView.tsx`. |
| Pipeline internals | [INGESTION_PIPELINE_CURRENT.md](INGESTION_PIPELINE_CURRENT.md), [INGESTION_PIPELINE_CHANGES.md](INGESTION_PIPELINE_CHANGES.md), [SIMILAR_QUESTIONS.md](SIMILAR_QUESTIONS.md) |

Writing a log entry never blocks or fails the action it records: errors are only written to the server log.
Entries for the older upload endpoints (`POST /pipeline/upload-question-paper`, `POST /admin/upload-question-paper`),
which the admin UI doesn't use, aren't recorded.
