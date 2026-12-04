# Zesto Review Insights

## How to run
```bash
cp .env.example .env        # fill in ONE key: GEMINI_API_KEY, OPENAI_API_KEY, GROQ_API_KEY or ANTHROPIC_API_KEY
docker compose up --build   # UI http://localhost:3000 · API http://localhost:8000/api/health
```
Differences from the starter: a **`worker`** service (same image as the backend) runs theme-finding in the background.
Each provider has its own model variable in `.env.example` (`GEMINI_MODEL`, `OPENAI_MODEL`, ...), so whichever key
you fill in already has a model. With no key, the app starts, imports reviews and shows a "no LLM key" banner; analysis
continues by itself after you add a key and restart. Tests: `docker compose exec backend python manage.py test`.
Scoring: on an empty database, `./scripts/evaluate.sh` (imports `data/reviews.csv`, waits, runs `check_labels.py`).

## Product
**User:** Priya, PM at Zesto. **Decision:** what to fix first and which team to send it to. She sees themes →
sub-themes with review counts and a negative/positive bar, sorts by "most negative", clicks any number to read the
reviews behind it, and filters by month, city, platform and rating.
**My feature: "What changed this month".** It shows which complaints grew or shrank compared with last month, as a
% of each month's reviews (so a busy month doesn't look worse just because it is bigger), plus a monthly trend for the
selected topic. Why: a PM opens this every week or so, and the useful question then is "what's new or getting worse",
not the all-time totals. **Bonus:** `POST /api/ask`. **Left out on purpose:** login, editing labels by hand, merging
themes in the UI, multiple apps or brands.

## Architecture
- **Data model:** `ImportJob` (one upload and its analysis status/progress) → `Review` (CSV row and analysis status) →
  `Mention` (review × `SubTheme` × sentiment) → `SubTheme` → `Theme`. Themes are rows, not constants; `source` says if
  a topic was found up front (`discovered`) or added while labelling (`emerged`). A review that is analysed but has no
  mentions is exported as `NONE`.
- **Endpoints:** fixed `health`, `import`, `export/labels.csv`, `ask`; for the UI `status`, `themes`, `reviews`
  (drill-down, paginated), `filters`, `changes`, `trend`, `jobs/<id>/retry`. Dashboard filters are query params on all of them.
- **Where theme-finding runs:** never in a request. `POST /api/import` stores reviews, creates a queued job and returns
  `202`. The worker polls the jobs table (the database is the queue, so no Redis or Celery). Two steps:
  (1) show the LLM a sample of reviews and let it **propose the theme list**; nothing is hard-coded, so new topics
  get their own themes; (2) label reviews in batches of 20, 3 in parallel; the LLM can add a sub-theme when nothing
  fits. Reviews with no letters (".", "👍") are `NONE` without an LLM call. Failed batches are retried in small batches,
  then marked failed (Retry button). Export returns `202` until the job is done. Why: an LLM pass over 300+ reviews takes
  minutes and hits rate limits; a request would time out, and a worker can resume after a restart.
- **`/api/ask`:** the LLM only turns the question into a JSON query plan (topic, filters, group-by). Django runs it and
  the sentence is built from those numbers in code, so the LLM never writes a number. Unknown topic → "can't answer".
- **LLM client:** one small `requests` client for the OpenAI-compatible chat API (OpenAI, Gemini, Groq and Anthropic all
  offer one). It retries on 429/5xx; a bad key or unknown model stops the job with a clear message.

## How well it works
`./scripts/evaluate.sh` with `<provider / model>`:
```
<paste check_labels.py output here>
```
Two cases it gets wrong (`python3 scripts/show_mistakes.py my_labels.csv`):
1. `<review id>: <what it did vs the label, and why>`
2. `<review id>: ...`

## AI tools
- **Claude (claude.ai):** generated the first version of most of the code (Django models and endpoints, worker, LLM
  prompts, React components), the tests and a draft of this README. `<Edit: what you checked, changed or fixed yourself.>`
- `<Any other tool you used, and for what.>`

## What I'd do next with another day
- A clean-up pass after labelling that merges near-duplicate "emerged" sub-themes and re-labels their reviews.
- Show Priya the theme list before labelling, and let her rename or merge themes; keep it stable across uploads.
- Measure accuracy per theme and per prompt version, and try few-shot examples for sarcasm and "nothing was missing".
- Alerts (email/Slack) when a complaint jumps; export "what changed" as a one-page weekly report.
- Production setup: gunicorn plus a built frontend, and a proper job lock if we ever run more than one worker.
