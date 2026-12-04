"""Theme finding: runs in the worker, never inside a web request.

Two steps per upload:
  1. build_themes:  show the LLM a sample of reviews and let it propose themes and sub-themes (nothing is hard-coded).
  2. label_reviews: send reviews in batches with that list; the LLM tags each review with sub-themes + sentiment.
     If a review raises something the list doesn't cover, the LLM may add a sub-theme ("emerged").
Reviews with no letters at all (".", "👍") are marked as no-content without calling the LLM.
"""
import difflib
import json
import logging
import random
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import prompts
from .llm import LLMClient, LLMConfigError, LLMError, get_client
from .models import ImportJob, Mention, Review, SubTheme, Theme

log = logging.getLogger(__name__)

MAX_THEMES = 15
MAX_SUB_THEMES = 8
SENTIMENTS = {"positive", "negative", "neutral"}


# --- entry point --------------------------------------------------------------------------------------------------

def run_job(job: ImportJob, client: LLMClient | None = None) -> ImportJob:
    client = client or get_client()
    if client is None:
        job.status = ImportJob.Status.WAITING_FOR_KEY
        job.error = ("No LLM key configured. Add GEMINI_API_KEY, OPENAI_API_KEY, GROQ_API_KEY or "
                     "ANTHROPIC_API_KEY to .env and restart (docker compose up).")
        job.save(update_fields=["status", "error"])
        return job

    job.started_at = job.started_at or timezone.now()
    job.error = ""
    job.save(update_fields=["started_at", "error"])
    try:
        todo = list(job.reviews.exclude(status=Review.Status.DONE))
        todo = _mark_empty_reviews(todo)

        if not job.themes_built:
            _set_status(job, ImportJob.Status.DISCOVERING)
            build_themes(client, todo or list(job.reviews.all()))
            job.themes_built = True
            job.save(update_fields=["themes_built"])

        _set_status(job, ImportJob.Status.LABELLING)
        _refresh_progress(job)
        left = label_reviews(client, todo, batch_size=settings.LLM_BATCH_SIZE, job=job)
        if left:  # second chance in small batches (bad JSON or a timeout usually affects a whole batch)
            left = label_reviews(client, left, batch_size=3, job=job)
        Review.objects.filter(pk__in=[r.pk for r in left]).update(status=Review.Status.FAILED)

        _refresh_progress(job)
        job.status = ImportJob.Status.DONE
        if job.failed_reviews:
            job.error = f"{job.failed_reviews} review(s) could not be analysed. Use 'Retry' to try them again."
    except LLMConfigError as exc:
        job.status, job.error = ImportJob.Status.FAILED, str(exc)
    except Exception as exc:  # keep the worker alive and tell the user what happened
        log.exception("Job %s failed", job.pk)
        job.status, job.error = ImportJob.Status.FAILED, f"Analysis stopped: {exc}"
    job.finished_at = timezone.now()
    job.save()
    return job


def _set_status(job, status):
    job.status = status
    job.save(update_fields=["status"])


def _refresh_progress(job):
    job.processed_reviews = job.reviews.filter(status=Review.Status.DONE).count()
    job.failed_reviews = job.reviews.filter(status=Review.Status.FAILED).count()
    job.save(update_fields=["processed_reviews", "failed_reviews"])


# --- no-content reviews -------------------------------------------------------------------------------------------

def has_letters(text: str) -> bool:
    """False for '.', '...', '👍' and similar. Short words like 'ok' or 'asdf' still go to the LLM."""
    return bool(re.search(r"[^\W\d_]{2,}", text or ""))


def _mark_empty_reviews(reviews):
    empty = [r for r in reviews if not has_letters(r.text)]
    if empty:
        Mention.objects.filter(review__in=empty).delete()
        Review.objects.filter(pk__in=[r.pk for r in empty]).update(status=Review.Status.DONE)
    return [r for r in reviews if has_letters(r.text)]


# --- step 1: build the theme list ---------------------------------------------------------------------------------

def build_themes(client: LLMClient, reviews: list[Review]) -> None:
    texts = list(dict.fromkeys(r.text.strip()[:400] for r in reviews if has_letters(r.text)))  # unique, in order
    random.Random(42).shuffle(texts)
    sample = texts[: settings.DISCOVERY_SAMPLE_SIZE]
    if not sample:
        return

    system = prompts.DISCOVER_SYSTEM
    if Theme.objects.exists():
        system += prompts.DISCOVER_EXTEND_NOTE.format(taxonomy=taxonomy_text())
    user = "Reviews:\n" + "\n".join(f"- {t}" for t in sample)
    data = client.complete_json(system, user)

    themes = data.get("themes") if isinstance(data, dict) else None
    if not isinstance(themes, list) or not themes:
        raise LLMError("The model returned no themes.")
    with transaction.atomic():
        for t in themes[:MAX_THEMES]:
            name = _clean_name(t.get("name"))
            if not name:
                continue
            theme = _find_theme(name) or Theme.objects.create(name=name, description=t.get("description", "")[:500])
            subs = t.get("sub_themes") or [{"name": name, "description": t.get("description", "")}]
            for s in subs[:MAX_SUB_THEMES]:
                sub_name = _clean_name(s.get("name") if isinstance(s, dict) else s)
                if sub_name and not _find_sub_theme_in(theme, sub_name):
                    SubTheme.objects.create(theme=theme, name=sub_name,
                                            description=(s.get("description", "") if isinstance(s, dict) else "")[:500])
    log.info("Theme list: %s themes, %s sub-themes", Theme.objects.count(), SubTheme.objects.count())


def taxonomy_text() -> str:
    lines = []
    for theme in Theme.objects.prefetch_related("sub_themes"):
        lines.append(f"- {theme.name}: {theme.description}".rstrip(": "))
        for sub in theme.sub_themes.all():
            lines.append(f"    - {sub.name}: {sub.description}".rstrip(": "))
    return "\n".join(lines)


# --- step 2: label reviews ----------------------------------------------------------------------------------------

def label_reviews(client: LLMClient, reviews: list[Review], batch_size: int, job: ImportJob | None = None):
    """Label reviews in parallel batches. Returns the reviews that got no answer (to retry or mark failed)."""
    if not reviews:
        return []
    system = prompts.LABEL_SYSTEM.format(taxonomy=taxonomy_text())
    batches = [reviews[i:i + batch_size] for i in range(0, len(reviews), batch_size)]
    left = []
    # Threads only wait on the LLM; every database write happens here, in this thread.
    with ThreadPoolExecutor(max_workers=max(1, settings.LLM_CONCURRENCY)) as pool:
        futures = {pool.submit(_label_batch, client, system, batch): batch for batch in batches}
        for future in as_completed(futures):
            batch = futures[future]
            try:
                results = future.result()
            except LLMConfigError:
                for f in futures:
                    f.cancel()
                raise
            except LLMError as exc:
                log.warning("Batch of %s failed: %s", len(batch), exc)
                results = {}
            for review in batch:
                if review.review_id in results:
                    save_topics(review, results[review.review_id])
                else:
                    left.append(review)
            if job:
                _refresh_progress(job)
    return left


def _label_batch(client: LLMClient, system: str, batch: list[Review]) -> dict:
    payload = [{"id": r.review_id, "rating": r.rating, "text": r.text[:1500]} for r in batch]
    user = ("Reviews (the rating is only context):\n" + json.dumps(payload, ensure_ascii=False))
    data = client.complete_json(system, user)
    results = {}
    for item in (data.get("results") or []) if isinstance(data, dict) else []:
        if isinstance(item, dict) and item.get("id"):
            topics = item.get("topics")
            results[str(item["id"]).strip()] = topics if isinstance(topics, list) else []
    return results


@transaction.atomic
def save_topics(review: Review, topics: list) -> None:
    """Replace a review's mentions with the given topics. An empty list means 'no real content' (NONE)."""
    Mention.objects.filter(review=review).delete()
    used_themes = set()
    for topic in topics:
        if not isinstance(topic, dict):
            continue
        sub_theme = resolve_sub_theme(topic.get("theme"), topic.get("sub_theme"))
        if sub_theme is None or sub_theme.theme_id in used_themes:
            continue  # one sub-theme per theme per review
        used_themes.add(sub_theme.theme_id)
        sentiment = str(topic.get("sentiment", "")).lower().strip()
        Mention.objects.create(review=review, sub_theme=sub_theme,
                               sentiment=sentiment if sentiment in SENTIMENTS else Mention.Sentiment.NEUTRAL)
    review.status = Review.Status.DONE
    review.save(update_fields=["status"])


def resolve_sub_theme(theme_name, sub_name) -> SubTheme | None:
    """Map the names the LLM gave back to our rows; create the topic if it is really new."""
    theme_name, sub_name = _clean_name(theme_name), _clean_name(sub_name)
    if not sub_name:
        return None
    theme = _find_theme(theme_name) if theme_name else None
    if theme:
        found = _find_sub_theme_in(theme, sub_name)
        if found:
            return found
    # Right sub-theme under the wrong theme name? Match the sub-theme name across all themes.
    candidates = [s for s in SubTheme.objects.select_related("theme") if _norm(s.name) == _norm(sub_name)]
    if len(candidates) == 1:
        return candidates[0]
    if theme is None:
        theme = Theme.objects.create(name=theme_name or sub_name, source=Theme.Source.EMERGED)
    sub, _ = SubTheme.objects.get_or_create(theme=theme, name=sub_name,
                                            defaults={"source": Theme.Source.EMERGED})
    return sub


def _find_theme(name: str) -> Theme | None:
    themes = list(Theme.objects.all())
    return _closest(name, themes)


def _find_sub_theme_in(theme: Theme, name: str) -> SubTheme | None:
    return _closest(name, list(theme.sub_themes.all()))


def _closest(name, objects):
    """Exact match after normalising ('Fees & Charges' == 'fees and charges'), else a very close spelling."""
    by_norm = {_norm(o.name): o for o in objects}
    key = _norm(name)
    if key in by_norm:
        return by_norm[key]
    close = difflib.get_close_matches(key, list(by_norm), n=1, cutoff=0.88)
    return by_norm[close[0]] if close else None


def _norm(name: str) -> str:
    name = (name or "").lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", name)


def _clean_name(name) -> str:
    if not isinstance(name, str):
        return ""
    name = re.sub(r"\s+", " ", name).strip(" -:*\"'")
    if name.upper() == "NONE":
        return ""
    return name[:100]
