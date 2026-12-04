"""POST /api/ask. The LLM only turns the question into a query plan; every number comes from the database
and the answer sentence is built from those numbers by code, so it cannot contain a guessed figure."""
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncMonth

from . import prompts
from .llm import LLMClient
from .models import Mention, Review, SubTheme, Theme
from .pipeline import _closest, taxonomy_text
from .queries import filter_options, month_label, parse_month

# group_by value -> field on Mention
GROUP_FIELDS = {
    "theme": "sub_theme__theme__name",
    "sub_theme": "sub_theme__name",
    "city": "review__city",
    "platform": "review__platform",
    "month": "month",
    "rating": "review__rating",
}
VERBS = {"negative": "complain about", "positive": "praise", "neutral": "mention (neutrally)", None: "mention"}


def answer_question(question: str, client: LLMClient) -> dict:
    options = filter_options()
    system = prompts.ASK_SYSTEM.format(
        taxonomy=taxonomy_text(),
        cities=", ".join(options["cities"]),
        platforms=", ".join(options["platforms"]),
        months=", ".join(m["value"] for m in options["months"]),
    )
    plan = client.complete_json(system, f"Question: {question}")
    return execute_plan(plan if isinstance(plan, dict) else {})


def cannot_answer(reason: str) -> dict:
    return {"answer": f"I can't answer that from the review data. {reason}".strip(), "evidence_review_ids": []}


def execute_plan(plan: dict) -> dict:
    if not plan.get("answerable", True):
        return cannot_answer(plan.get("reason") or "")

    # 1. What topic is the question about?
    theme = sub_theme = None
    if plan.get("sub_theme"):
        sub_theme = _closest(plan["sub_theme"], list(SubTheme.objects.select_related("theme")))
        if sub_theme is None:
            return cannot_answer(f"There is no topic called '{plan['sub_theme']}'.")
    elif plan.get("theme"):
        theme = _closest(plan["theme"], list(Theme.objects.all()))
        if theme is None:
            return cannot_answer(f"There is no theme called '{plan['theme']}'.")
    sentiment = plan.get("sentiment") if plan.get("sentiment") in ("positive", "negative", "neutral") else None
    word = (plan.get("text_contains") or "").strip()[:50]
    group_by = plan.get("group_by") if plan.get("group_by") in GROUP_FIELDS else None
    metric = "avg_rating" if plan.get("metric") == "avg_rating" else "reviews"
    descending = plan.get("order") != "asc"
    try:
        limit = min(max(int(plan.get("limit") or 5), 1), 12)
    except (TypeError, ValueError):
        limit = 5

    # 2. Which reviews are in scope (city / platform / month / rating)?
    scope = Review.objects.filter(status=Review.Status.DONE)
    scope_words = []
    if plan.get("city"):
        scope = scope.filter(city__iexact=plan["city"])
        scope_words.append(f"in {plan['city']}")
    if plan.get("platform"):
        scope = scope.filter(platform__iexact=plan["platform"])
        scope_words.append(f"on {plan['platform']}")
    if month := parse_month(plan.get("month")):
        scope = scope.filter(date__year=month.year, date__month=month.month)
        scope_words.append(f"in {month_label(month)}")
    lo, hi = _rating(plan.get("min_rating")), _rating(plan.get("max_rating"))
    if lo:
        scope = scope.filter(rating__gte=lo)
    if hi:
        scope = scope.filter(rating__lte=hi)
    if lo or hi:
        scope_words.append(f"rated {lo or 1}-{hi or 5} stars")
    where = " ".join(scope_words)

    # 3. Which of those match the topic / sentiment / word?
    mention_q = Q()
    if sub_theme:
        mention_q &= Q(sub_theme=sub_theme)
    elif theme:
        mention_q &= Q(sub_theme__theme=theme)
    if sentiment:
        mention_q &= Q(sentiment=sentiment)
    searched = scope.filter(text__icontains=word) if word else scope
    mentions = Mention.objects.filter(review__in=searched).filter(mention_q)
    topic_given = bool(sub_theme or theme or sentiment)
    matching = searched.filter(pk__in=mentions.values("review_id")) if topic_given else searched
    subject = _subject(sub_theme, theme, word)

    if not matching.exists():
        return {"answer": _tidy(f"No reviews {where} {VERBS[sentiment]} {subject}."), "evidence_review_ids": []}
    evidence = list(matching.order_by("-date", "review_id").values_list("review_id", flat=True)[:5])

    # 4. Compute and phrase the answer.
    if group_by:
        lines = _grouped(group_by, metric, scope, mentions, matching, topic_given, sentiment, limit, descending)
        if metric == "avg_rating":
            what = "Average rating"
        elif topic_given or word:
            what = f"Reviews that {VERBS[sentiment]} {subject}"
        else:
            what = "Reviews"
        order = "" if group_by == "month" else (" (highest first)" if descending else " (lowest first)")
        label = group_by.replace("_", "-")
        return {"answer": _tidy(f"{what} {where}, by {label}{order}: " + "; ".join(lines) + "."),
                "evidence_review_ids": evidence}

    total, n = scope.count(), matching.count()
    if metric == "avg_rating":
        avg = matching.aggregate(a=Avg("rating"))["a"] or 0
        answer = f"Reviews {where} that {VERBS[sentiment]} {subject} have an average rating of {avg:.1f} stars ({n} reviews)."
    else:
        answer = f"{n} of {total} reviews {where} ({100 * n / total:.1f}%) {VERBS[sentiment]} {subject}."
        if (sub_theme or theme) and not sentiment:
            split = dict(mentions.values_list("sentiment").annotate(c=Count("review_id", distinct=True)))
            answer += f" {split.get('negative', 0)} negative, {split.get('positive', 0)} positive"
            answer += f", {split['neutral']} neutral." if split.get("neutral") else "."
    return {"answer": _tidy(answer), "evidence_review_ids": evidence}


def _grouped(group_by, metric, scope, mentions, matching, topic_given, sentiment, limit, descending) -> list[str]:
    if group_by in ("theme", "sub_theme") or topic_given:
        # count per group from the matching mentions (keeps the per-topic sentiment)
        qs = mentions.annotate(month=TruncMonth("review__date")) if group_by == "month" else mentions
        key = GROUP_FIELDS[group_by]
        rows = list(qs.values(key).annotate(
            n=Count("review_id", distinct=True),
            neg=Count("review_id", distinct=True, filter=Q(sentiment="negative")),
            pos=Count("review_id", distinct=True, filter=Q(sentiment="positive")),
            avg=Avg("review__rating"),
        ))
    else:
        # no topic: plain review counts (e.g. "which city has the most reviews?")
        key = GROUP_FIELDS[group_by].replace("review__", "")
        qs = matching.annotate(month=TruncMonth("date")) if group_by == "month" else matching
        rows = list(qs.values(key).annotate(n=Count("id"), avg=Avg("rating")))
    rows = [r for r in rows if r[key] not in (None, "")]

    if group_by == "month":
        totals = {r["month"]: r["n"] for r in
                  scope.annotate(month=TruncMonth("date")).values("month").annotate(n=Count("id"))}
        rows.sort(key=lambda r: r[key])
    else:
        sort_field = "avg" if metric == "avg_rating" else "n"
        rows.sort(key=lambda r: str(r[key]))  # ties stay in alphabetical order
        rows.sort(key=lambda r: r[sort_field] or 0, reverse=descending)
        rows = rows[:limit]

    lines = []
    for r in rows:
        label = month_label(r[key]) if group_by == "month" else f"{r[key]}{' stars' if group_by == 'rating' else ''}"
        if metric == "avg_rating":
            lines.append(f"{label} {r['avg']:.1f} stars ({r['n']} reviews)")
        elif group_by == "month" and totals.get(r[key]):
            lines.append(f"{label} {r['n']} ({100 * r['n'] / totals[r[key]]:.0f}% of {totals[r[key]]} reviews)")
        elif "neg" in r and not sentiment:
            lines.append(f"{label} {r['n']} ({r['neg']} negative, {r['pos']} positive)")
        else:
            lines.append(f"{label} {r['n']}")
    return lines


def _rating(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if 1 <= value <= 5 else None


def _subject(sub_theme, theme, word):
    if sub_theme:
        return f"{sub_theme.name} ({sub_theme.theme.name})"
    if theme:
        return theme.name
    if word:
        return f"'{word}'"
    return "something"


def _tidy(text: str) -> str:
    return " ".join(text.split()).replace(" ,", ",").replace(" .", ".")
