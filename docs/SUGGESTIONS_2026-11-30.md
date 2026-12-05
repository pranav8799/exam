# Suggestions for review (30 Nov 2026)

Tick what you want built and send it back. Nothing below is implemented yet; each item says what it needs.

Already done in this round (for reference): Questions-tab filters are now searchable multi-selects; exam tags read "UPSCCS (1981)"; the "60s" tag is gone from similar questions; Time Management, Today's Study Log and Synced Guest Sessions are off the dashboard; mistakes can be solved on the Mistake Notebook page.

---

## 1. What to put on the dashboard instead (please pick)

The removed sections left room for one or two cards. These use data the app already has, so each is mostly frontend work.

| # | Card | What the student sees | Data source (exists today) |
|---|---|---|---|
| D1 | **Today's goal** | A ring: "18 / 30 questions today", streak, and a "Practise 12 more" button | `today_questions_attempted`, streak in the header |
| D2 | **Continue where you left off** | The in-progress test with its progress ("Q34 of 100 · 41 min left") and a Resume button | In-progress attempts |
| D3 | **Mistakes waiting** | "14 questions in your Mistake Notebook, 5 missed twice" with "Solve now" | Mistake Notebook counts |
| D4 | **Weakest topics to practise** | 3 lowest-accuracy topics, each with a one-click 10-question practice | Subject/topic accuracy |
| D5 | **Today's study plan** | Tasks scheduled for today in the Study Planner, tick to complete | Study Planner tasks |
| D6 | **Exam countdown** | Days to the target exam and how many PYQs that means per day to cover the bank | Target exam in profile + question bank count |
| D7 | **Today's current affairs** | The 3 latest current-affairs items with a link to the page | Current Affairs |

My recommendation: **D1 + D2** at the top (they drive daily action), **D3** next to Subject Accuracy.

---

## 2. Light and dark mode: scope and plan (please confirm)

The app used to have a dark mode; it was switched off (`GlobalThemeToggle` returns nothing and `useTheme` forces light). Dark colour tokens still exist in `styles/index.css` under `.dark`, but most screens don't use them:

- **127 component files hard-code about 2,500 colours** (e.g. `#E2E8F0`, `#FFFFFF`, `#334155`) instead of tokens, so they would stay light in dark mode.
- Many headings use `--deep-navy` as **text** colour, which has no dark value, so text disappears (seen on the rank cards).
- Charts (Recharts) take colours as props, so each needs theme-aware values.

**Proposed plan**
1. Bring back the toggle (header button + "System / Light / Dark" in Profile), saved per user, defaulting to the system setting.
2. Add the missing tokens (`--text-heading`, chart palette, success/warning/danger text and backgrounds) with light and dark values.
3. Replace hard-coded colours with tokens screen by screen, in this order: student layout and sidebar → dashboard → test screens → reports/analytics → practice/PYQ pages → remaining student pages → admin.
4. Check contrast on each screen in both modes.

This touches almost every page, so it's best done as its own piece of work, screen group by screen group, with screenshots for you to check. Estimate: the student-facing screens first (largest share), admin after.

---

## 3. Other suggestions for the whole project

### Practice and revision
| # | Feature | Why it helps |
|---|---|---|
| P1 | **Notes on questions** | Students write their own one-line note on any question; shows on bookmarks, the mistake notebook and the review. (The database column already exists.) |
| P2 | **"Reserve for round 2"** | Mark a question during a test to revisit in a second pass before submitting. Round tracking already exists. |
| P3 | **Flashcards from mistakes** | Turn notebook questions into quick flip cards (question → correct answer + one-line reason) for 5-minute revision. |
| P4 | **Timed sectional tests** | 15-question timed drills per subject, with a speed score. |
| P5 | **Keyboard shortcuts in tests** | A/B/C/D to pick, N/P for next/previous, M to mark for review. |

### Analysis
| # | Feature | Why it helps |
|---|---|---|
| A1 | **"Where you lost marks" summary** | One line per cause: wrong answers, negative marking, skipped easy questions, time. The PRD's headline promise. |
| A2 | **Improvement tracker** | Per topic: accuracy over time, times revised, last revised date. |
| A3 | **Compare two tests** | Side-by-side score, accuracy and subject split of any two attempts. |
| A4 | **Download report as PDF** | Students share or print their test report. |

### Engagement
| # | Feature | Why it helps |
|---|---|---|
| E1 | **Daily challenge** | One question a day for everyone, with how others answered (the new chart) at the end. |
| E2 | **Weekly goal and streak freeze** | A weekly target and one missed day allowed, so streaks don't break on a single bad day. |
| E3 | **Browser push reminders** | Revision-due and streak reminders outside the app (today: in-app bell and email only). |

### Experience
| # | Feature | Why it helps |
|---|---|---|
| X1 | **Light and dark mode** | See section 2. |
| X2 | **Global search for questions** | Find any PYQ by keyword from the header search, open it, and practise. |
| X3 | **Hindi/Marathi for the practice filter bar and similar-questions panel** | These two still show English only. |
| X4 | **Empty-state guidance** | Every empty card says what to do next (one button), instead of "No data". |
| X5 | **Install as an app (PWA)** | Home-screen icon and faster repeat loads on phones. |

### Marketing site (port 4321)
| # | Feature | Why it helps |
|---|---|---|
| M1 | **Public question pages** | One page per PYQ for search engines; the biggest SEO gain. |
| M2 | **"Try 10 questions free" on the home page** | Lets visitors use the product before signing up. |
| M3 | **Live numbers** | Questions in the bank, papers covered, students practising (real counts). |

---

## 4. Your decisions

- Dashboard cards: ☐ D1 ☐ D2 ☐ D3 ☐ D4 ☐ D5 ☐ D6 ☐ D7
- Dark mode: ☐ start with student screens ☐ later
- Other features (write the codes, e.g. P1, A1, E1):
- Marketing site changes you want:
