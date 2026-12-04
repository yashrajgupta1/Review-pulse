from django.db import connection
from django.db.models import Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import queries
from .ask import answer_question
from .export import labels_csv
from .importer import ImportErrorWithMessage, import_reviews_csv
from .llm import LLMError, describe_config, get_client
from .models import ImportJob, Review
from .serializers import ImportJobSerializer, ReviewSerializer


# --- fixed endpoints (used by the grading script) -----------------------------------------------------------------

@api_view(["GET"])
def health(request):
    connection.ensure_connection()
    ImportJob.objects.exists()  # fails until migrations have run
    return Response({"status": "ok", "llm_configured": describe_config()["configured"]})


@api_view(["POST"])
def import_reviews(request):
    upload = request.FILES.get("file")
    if upload is None:
        return Response({"detail": "Upload the CSV in a form field named 'file'."}, status=400)
    try:
        result = import_reviews_csv(upload)
    except ImportErrorWithMessage as exc:
        return Response({"detail": str(exc)}, status=400)
    if result.job is None:
        return Response({"detail": "No new reviews in this file.", "imported": 0, "skipped": result.skipped},
                        status=400)
    return Response(
        {"job": ImportJobSerializer(result.job).data, "imported": result.imported,
         "skipped": result.skipped, "llm_configured": describe_config()["configured"]},
        status=status.HTTP_202_ACCEPTED,  # accepted: themes are worked out in the background
    )


@api_view(["GET"])
def export_labels(request):
    if not Review.objects.exists():
        return Response({"detail": "No reviews imported yet."}, status=404)
    waiting = ImportJob.objects.filter(status=ImportJob.Status.WAITING_FOR_KEY).first()
    if waiting:
        return Response({"detail": waiting.error}, status=503)
    running = ImportJob.objects.filter(status__in=ImportJob.RUNNING).first()
    if running:
        return Response({"detail": "Themes are still being worked out.",
                         "job": ImportJobSerializer(running).data}, status=202)
    broken = ImportJob.objects.filter(status=ImportJob.Status.FAILED,
                                      reviews__status=Review.Status.PENDING).distinct().first()
    if broken:
        return Response({"detail": broken.error}, status=503)
    response = HttpResponse(labels_csv(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="labels.csv"'
    return response


@api_view(["POST"])
def ask(request):
    question = str(request.data.get("question", "")).strip()
    if not question:
        return Response({"detail": "Send {\"question\": \"...\"}."}, status=400)
    client = get_client()
    if client is None:
        return Response({"answer": "Ask needs an LLM key. Add one to .env and restart.",
                         "evidence_review_ids": []}, status=503)
    if not Review.objects.filter(status=Review.Status.DONE).exists():
        return Response({"answer": "No reviews have been analysed yet, so I can't answer.",
                         "evidence_review_ids": []}, status=409)
    try:
        return Response(answer_question(question[:500], client))
    except LLMError as exc:
        return Response({"answer": f"The LLM call failed: {exc}", "evidence_review_ids": []}, status=502)


# --- endpoints for the dashboard ----------------------------------------------------------------------------------

@api_view(["GET"])
def app_status(request):
    """Everything the UI needs to decide which banner to show."""
    latest = ImportJob.objects.first()
    return Response({
        "llm": describe_config(),
        "reviews": Review.objects.count(),
        "analysed": Review.objects.filter(status=Review.Status.DONE).count(),
        "latest_job": ImportJobSerializer(latest).data if latest else None,
    })


@api_view(["POST"])
def retry_job(request, job_id):
    job = ImportJob.objects.filter(pk=job_id).first()
    if job is None:
        return Response({"detail": "No such import."}, status=404)
    if job.status in (ImportJob.Status.DISCOVERING, ImportJob.Status.LABELLING):
        return Response({"detail": "This import is still running."}, status=409)
    job.reviews.filter(status=Review.Status.FAILED).update(status=Review.Status.PENDING)
    job.status, job.error, job.finished_at = ImportJob.Status.QUEUED, "", None
    job.save(update_fields=["status", "error", "finished_at"])
    return Response(ImportJobSerializer(job).data, status=202)


@api_view(["GET"])
def themes(request):
    return Response(queries.theme_summary(request.query_params))


@api_view(["GET"])
def filters(request):
    return Response(queries.filter_options())


@api_view(["GET"])
def changes(request):
    return Response(queries.month_changes(request.query_params))


@api_view(["GET"])
def trend(request):
    return Response(queries.trend(request.query_params))


@api_view(["GET"])
def reviews(request):
    """Reviews behind a number. Filters: theme, sub_theme, sentiment, none=1, q, ids, plus the dashboard filters."""
    p = request.query_params
    qs = Review.objects.filter(queries.review_filters(p))
    if p.get("ids"):
        qs = qs.filter(review_id__in=[i.strip() for i in p["ids"].split(",") if i.strip()])
    if p.get("none") == "1":
        qs = qs.filter(status=Review.Status.DONE, mentions__isnull=True)

    mention_q = Q()  # theme and sentiment must match the SAME mention, so build one filter
    if p.get("sub_theme"):
        mention_q &= Q(mentions__sub_theme_id=p["sub_theme"])
    elif p.get("theme"):
        mention_q &= Q(mentions__sub_theme__theme_id=p["theme"])
    if p.get("sentiment") in ("positive", "negative", "neutral"):
        mention_q &= Q(mentions__sentiment=p["sentiment"])
    if mention_q:
        qs = qs.filter(mention_q).distinct()
    if p.get("q"):
        qs = qs.filter(text__icontains=p["q"])

    page_size = min(max(_int(p.get("page_size"), 20), 1), 100)
    page = max(_int(p.get("page"), 1), 1)
    total = qs.count()
    items = qs.prefetch_related("mentions__sub_theme__theme")[(page - 1) * page_size: page * page_size]
    return Response({"count": total, "page": page, "page_size": page_size,
                     "results": ReviewSerializer(items, many=True).data})


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
