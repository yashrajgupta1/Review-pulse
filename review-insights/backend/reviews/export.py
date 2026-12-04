"""Labels export: one row per (review, theme), NONE for reviews with no real content."""
import csv
import io

from .models import Review

HEADER = ["review_id", "theme", "sub_theme", "sentiment"]


def label_rows() -> list[list[str]]:
    rows = []
    reviews = (Review.objects.filter(status=Review.Status.DONE)
               .prefetch_related("mentions__sub_theme__theme").order_by("review_id"))
    for review in reviews:
        by_theme = {}  # theme name -> (first sub-theme name, [sentiments])
        for m in sorted(review.mentions.all(), key=lambda m: m.id):
            sub, sentiments = by_theme.setdefault(m.sub_theme.theme.name, (m.sub_theme.name, []))
            sentiments.append(m.sentiment)
        if not by_theme:
            rows.append([review.review_id, "NONE", "NONE", "neutral"])
            continue
        for theme, (sub, sentiments) in by_theme.items():
            rows.append([review.review_id, theme, sub, merge_sentiments(sentiments)])
    return rows


def merge_sentiments(sentiments: list[str]) -> str:
    """If one review has two sub-themes of the same theme: a complaint outweighs praise."""
    for s in ("negative", "positive"):
        if s in sentiments:
            return s
    return "neutral"


def labels_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(label_rows())
    return out.getvalue()
