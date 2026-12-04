"""Read-side queries for the dashboard: filters, theme counts, month-over-month changes, trends."""
import re
from datetime import date

from django.db.models import Count, Q
from django.db.models.functions import TruncMonth

from .models import Mention, Review, Theme

MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def parse_month(value) -> date | None:
    match = MONTH_RE.match(value or "")
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    return date(year, month, 1) if 1 <= month <= 12 else None


def previous_month(month: date) -> date:
    return date(month.year - 1, 12, 1) if month.month == 1 else date(month.year, month.month - 1, 1)


def month_label(month: date) -> str:
    return month.strftime("%b %Y")


def review_filters(params, include_month=True) -> Q:
    """Q object for the dashboard filters: city, platform, month (YYYY-MM), rating (e.g. "1" or "1,2")."""
    q = Q()
    if params.get("city"):
        q &= Q(city__iexact=params["city"])
    if params.get("platform"):
        q &= Q(platform__iexact=params["platform"])
    if include_month and (month := parse_month(params.get("month"))):
        q &= Q(date__year=month.year, date__month=month.month)
    ratings = [int(r) for r in str(params.get("rating") or "").split(",") if r.strip().isdigit()]
    if ratings:
        q &= Q(rating__in=ratings)
    return q


def analysed_reviews(params, include_month=True):
    return Review.objects.filter(status=Review.Status.DONE).filter(review_filters(params, include_month))


def _split(rows, key):
    """[{key: x, sentiment: s, n: 3}, ...] -> {x: {"positive": .., "negative": .., "neutral": ..}}"""
    out = {}
    for row in rows:
        out.setdefault(row[key], {"positive": 0, "negative": 0, "neutral": 0})[row["sentiment"]] = row["n"]
    return out


def theme_summary(params) -> dict:
    reviews = analysed_reviews(params)
    mentions = Mention.objects.filter(review__in=reviews)

    def counts(field):
        totals = {r[field]: r["n"] for r in mentions.values(field).annotate(n=Count("review_id", distinct=True))}
        split = _split(mentions.values(field, "sentiment").annotate(n=Count("review_id", distinct=True)), field)
        return totals, split

    theme_totals, theme_split = counts("sub_theme__theme_id")
    sub_totals, sub_split = counts("sub_theme_id")
    empty = {"positive": 0, "negative": 0, "neutral": 0}

    themes = []
    for theme in Theme.objects.prefetch_related("sub_themes"):
        if not theme_totals.get(theme.id):
            continue
        subs = [
            {"id": s.id, "name": s.name, "description": s.description, "source": s.source,
             "reviews": sub_totals[s.id], **sub_split.get(s.id, empty)}
            for s in theme.sub_themes.all() if sub_totals.get(s.id)
        ]
        subs.sort(key=lambda s: -s["reviews"])
        themes.append({"id": theme.id, "name": theme.name, "description": theme.description,
                       "source": theme.source, "reviews": theme_totals[theme.id],
                       **theme_split.get(theme.id, empty), "sub_themes": subs})
    themes.sort(key=lambda t: -t["reviews"])

    return {
        "total_reviews": reviews.count(),
        "no_content_reviews": reviews.filter(mentions__isnull=True).count(),
        "themes": themes,
    }


def filter_options() -> dict:
    reviews = Review.objects.all()
    months = (reviews.exclude(date=None).annotate(m=TruncMonth("date")).values_list("m", flat=True)
              .distinct().order_by("m"))
    return {
        "cities": sorted(set(reviews.exclude(city="").values_list("city", flat=True))),
        "platforms": sorted(set(reviews.exclude(platform="").values_list("platform", flat=True))),
        "months": [{"value": m.strftime("%Y-%m"), "label": month_label(m)} for m in months],
        "ratings": [1, 2, 3, 4, 5],
    }


def monthly_counts(reviews, mention_filter: Q | None = None) -> dict:
    """{month: {"reviews": n, "positive": .., "negative": .., "neutral": .., "mentions": ..}}"""
    out = {}
    for row in reviews.exclude(date=None).annotate(m=TruncMonth("date")).values("m").annotate(n=Count("id")):
        out[row["m"]] = {"reviews": row["n"], "mentions": 0, "positive": 0, "negative": 0, "neutral": 0}
    if mention_filter is not None:
        rows = (Mention.objects.filter(review__in=reviews.exclude(date=None)).filter(mention_filter)
                .annotate(m=TruncMonth("review__date")).values("m", "sentiment")
                .annotate(n=Count("review_id", distinct=True)))
        for row in rows:
            out[row["m"]][row["sentiment"]] = row["n"]
        totals = (Mention.objects.filter(review__in=reviews.exclude(date=None)).filter(mention_filter)
                  .annotate(m=TruncMonth("review__date")).values("m")
                  .annotate(n=Count("review_id", distinct=True)))
        for row in totals:
            out[row["m"]]["mentions"] = row["n"]
    return out


def trend(params) -> list:
    """Monthly series for the selected theme / sub-theme (or all topics), with the dashboard filters."""
    mention_filter = Q()
    if params.get("sub_theme"):
        mention_filter &= Q(sub_theme_id=params["sub_theme"])
    elif params.get("theme"):
        mention_filter &= Q(sub_theme__theme_id=params["theme"])
    data = monthly_counts(analysed_reviews(params, include_month=False), mention_filter)
    return [{"month": m.strftime("%Y-%m"), "label": month_label(m), **v} for m, v in sorted(data.items())]


def month_changes(params, min_reviews=2) -> dict:
    """What changed: share of reviews complaining about each sub-theme, this month vs the month before.

    Shares (not raw counts) so a month with more reviews doesn't look worse just because it is bigger.
    """
    base = analysed_reviews(params, include_month=False)
    months = sorted(monthly_counts(base))
    if not months:
        return {"month": None, "previous_month": None, "rising": [], "falling": [], "new": []}
    month = parse_month(params.get("month")) or months[-1]
    prev = previous_month(month)

    totals = {m: v["reviews"] for m, v in monthly_counts(base).items()}
    this_total, prev_total = totals.get(month, 0), totals.get(prev, 0)

    rows = (Mention.objects.filter(review__in=base.exclude(date=None), sentiment=Mention.Sentiment.NEGATIVE)
            .annotate(m=TruncMonth("review__date"))
            .values("sub_theme_id", "sub_theme__name", "sub_theme__theme_id", "sub_theme__theme__name", "m")
            .annotate(n=Count("review_id", distinct=True)))
    per_sub = {}
    for r in rows:
        item = per_sub.setdefault(r["sub_theme_id"], {
            "sub_theme_id": r["sub_theme_id"], "sub_theme": r["sub_theme__name"],
            "theme_id": r["sub_theme__theme_id"], "theme": r["sub_theme__theme__name"], "by_month": {}})
        item["by_month"][r["m"]] = r["n"]

    def pct(n, total):
        return round(100 * n / total, 1) if total else 0.0

    changes, new = [], []
    for item in per_sub.values():
        now, before = item["by_month"].get(month, 0), item["by_month"].get(prev, 0)
        earlier = sum(n for m, n in item["by_month"].items() if m < month)
        entry = {k: item[k] for k in ("sub_theme_id", "sub_theme", "theme_id", "theme")}
        entry.update(this_month=now, previous_month=before,
                     this_share=pct(now, this_total), previous_share=pct(before, prev_total))
        entry["change_pp"] = round(entry["this_share"] - entry["previous_share"], 1)
        if now >= min_reviews and earlier == 0:
            new.append(entry)
        elif prev_total and max(now, before) >= min_reviews:
            changes.append(entry)

    rising = sorted([c for c in changes if c["change_pp"] > 0], key=lambda c: -c["change_pp"])[:5]
    falling = sorted([c for c in changes if c["change_pp"] < 0], key=lambda c: c["change_pp"])[:5]
    return {
        "month": month.strftime("%Y-%m"), "month_label": month_label(month),
        "previous_month": prev.strftime("%Y-%m") if prev_total else None,
        "previous_month_label": month_label(prev) if prev_total else None,
        "reviews_this_month": this_total, "reviews_previous_month": prev_total,
        "rising": rising, "falling": falling, "new": sorted(new, key=lambda c: -c["this_month"]),
    }
