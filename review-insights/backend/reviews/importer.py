"""Read an uploaded reviews CSV, validate it and store the reviews."""
import csv
import io
from dataclasses import dataclass, field
from datetime import date

from django.conf import settings
from django.db import transaction

from .models import ImportJob, Review

REQUIRED_COLUMNS = ["review_id", "date", "city", "platform", "rating", "review_text"]


class ImportErrorWithMessage(Exception):
    """The whole file is unusable; the message is shown to the user."""


@dataclass
class ImportResult:
    job: ImportJob | None
    imported: int = 0
    skipped: list = field(default_factory=list)  # [{"row": 3, "review_id": "...", "reason": "..."}]


def import_reviews_csv(uploaded_file) -> ImportResult:
    rows = _read_rows(uploaded_file)
    if len(rows) > settings.MAX_IMPORT_ROWS:
        raise ImportErrorWithMessage(
            f"The file has {len(rows)} rows; the limit is {settings.MAX_IMPORT_ROWS} per upload."
        )

    existing_ids = set(Review.objects.values_list("review_id", flat=True))
    seen, valid, skipped = set(), [], []
    for line_no, row in enumerate(rows, start=2):  # line 1 is the header
        review_id = row["review_id"]
        if not review_id:
            skipped.append({"row": line_no, "review_id": "", "reason": "missing review_id"})
            continue
        if review_id in seen or review_id in existing_ids:
            skipped.append({"row": line_no, "review_id": review_id, "reason": "duplicate review_id"})
            continue
        seen.add(review_id)
        valid.append(
            dict(
                review_id=review_id[:64],
                date=_parse_date(row["date"]),
                city=row["city"][:100],
                platform=row["platform"].lower()[:50],
                rating=_parse_rating(row["rating"]),
                text=row["review_text"],
            )
        )

    if not valid:
        return ImportResult(job=None, imported=0, skipped=skipped)

    with transaction.atomic():
        job = ImportJob.objects.create(
            file_name=getattr(uploaded_file, "name", "")[:255], total_reviews=len(valid)
        )
        Review.objects.bulk_create([Review(job=job, **r) for r in valid])
    return ImportResult(job=job, imported=len(valid), skipped=skipped)


def _read_rows(uploaded_file) -> list[dict]:
    raw = uploaded_file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportErrorWithMessage("The file is not UTF-8 text. Please upload a CSV file.")
    reader = csv.DictReader(io.StringIO(text))
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ImportErrorWithMessage(
            f"Missing column(s): {', '.join(missing)}. Expected: {', '.join(REQUIRED_COLUMNS)}."
        )
    rows = []
    for raw_row in reader:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items() if k}
        if any(row.values()):  # skip completely blank lines
            rows.append(row)
    return rows


def _parse_date(value: str):
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _parse_rating(value: str):
    try:
        rating = int(float(value))
    except ValueError:
        return None
    return rating if 1 <= rating <= 5 else None
