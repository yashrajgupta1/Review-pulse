"""Background worker: `python manage.py run_worker` (its own container in docker-compose).

The database is the queue: POST /api/import creates an ImportJob with status "queued" and returns at once;
this loop picks queued jobs up one at a time and runs the theme pipeline. One worker is enough for this app.
"""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import OperationalError, ProgrammingError, close_old_connections
from django.utils import autoreload

from reviews.llm import get_client
from reviews.models import ImportJob
from reviews.pipeline import run_job

log = logging.getLogger("reviews")
POLL_SECONDS = 2


class Command(BaseCommand):
    help = "Process queued review imports (theme discovery + labelling)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process what is queued, then exit.")
        parser.add_argument("--noreload", action="store_true", help="Don't restart when code changes.")

    def handle(self, *args, **options):
        if options["once"] or options["noreload"]:
            self.loop(once=options["once"])
        else:
            autoreload.run_with_reloader(self.loop)  # like runserver: edit pipeline code, worker restarts

    def loop(self, once=False):
        self.wait_for_database()
        self.requeue_unfinished()
        log.info("Worker ready. LLM: %s", get_client().provider if get_client() else "not configured")
        while True:
            close_old_connections()
            job = ImportJob.objects.filter(status=ImportJob.Status.QUEUED).order_by("created_at").first()
            if job:
                log.info("Starting %s (%s reviews)", job, job.total_reviews)
                run_job(job)
                log.info("Finished %s: %s", job, job.status)
                continue
            if once:
                return
            time.sleep(POLL_SECONDS)

    def wait_for_database(self):
        while True:
            try:
                ImportJob.objects.exists()
                return
            except (OperationalError, ProgrammingError):
                log.info("Waiting for the database and migrations...")
                close_old_connections()
                time.sleep(POLL_SECONDS)

    def requeue_unfinished(self):
        """Jobs left half-done by a restart start again (finished reviews are skipped).
        Jobs that were waiting for a key start again if a key is now configured."""
        statuses = [ImportJob.Status.DISCOVERING, ImportJob.Status.LABELLING]
        if get_client():
            statuses.append(ImportJob.Status.WAITING_FOR_KEY)
        ImportJob.objects.filter(status__in=statuses).update(status=ImportJob.Status.QUEUED)
