import csv
import io
from unittest import mock

from django.test import TestCase

from reviews.llm import LLMConfigError, parse_json
from reviews.models import ImportJob, Mention, Review, SubTheme, Theme
from reviews.pipeline import has_letters, run_job

from .helpers import FakeLLM, csv_file


def import_and_run(test, llm, text=None):
    test.client.post("/api/import", {"file": csv_file(text) if text else csv_file()})
    job = ImportJob.objects.get()
    return run_job(job, client=llm)


def read_export(resp):
    return list(csv.reader(io.StringIO(resp.content.decode())))


class PipelineTests(TestCase):
    def test_full_run_builds_themes_and_labels_every_review(self):
        job = import_and_run(self, FakeLLM())

        self.assertEqual(job.status, ImportJob.Status.DONE)
        self.assertEqual(job.processed_reviews, 4)
        self.assertEqual(set(Theme.objects.values_list("name", flat=True)),
                         {"Delivery", "Food Quality", "Customer Support"})
        t1 = {(m.sub_theme.name, m.sentiment) for m in Mention.objects.filter(review__review_id="T-1")}
        self.assertEqual(t1, {("Temperature", "negative"), ("Rider Behaviour", "negative")})

    def test_llm_names_are_matched_loosely(self):
        import_and_run(self, FakeLLM())  # the fake answers "delivery" / "delivery time" in lower case
        mention = Mention.objects.get(review__review_id="T-2")
        self.assertEqual(mention.sub_theme.name, "Delivery Time")
        self.assertEqual(SubTheme.objects.filter(name__iexact="delivery time").count(), 1)

    def test_topics_not_in_the_list_are_added_as_new(self):
        import_and_run(self, FakeLLM())
        refunds = SubTheme.objects.get(name="Refunds")
        self.assertEqual(refunds.theme.name, "Customer Support")
        self.assertEqual(refunds.source, Theme.Source.EMERGED)

    def test_emoji_only_review_is_no_content_without_asking_the_llm(self):
        self.assertFalse(has_letters("👍"))
        self.assertFalse(has_letters("..."))
        self.assertTrue(has_letters("ok"))
        import_and_run(self, FakeLLM())
        review = Review.objects.get(review_id="T-3")
        self.assertEqual(review.status, Review.Status.DONE)
        self.assertFalse(review.mentions.exists())

    def test_reviews_the_llm_skips_are_retried_then_marked_failed(self):
        llm = FakeLLM(fail_ids={"T-4"})
        job = import_and_run(self, llm)

        self.assertEqual(job.status, ImportJob.Status.DONE)
        self.assertEqual(job.failed_reviews, 1)
        self.assertEqual(Review.objects.get(review_id="T-4").status, Review.Status.FAILED)
        self.assertIn("could not be analysed", job.error)

    def test_no_key_means_waiting_not_crashing(self):
        self.client.post("/api/import", {"file": csv_file()})
        with mock.patch("reviews.pipeline.get_client", return_value=None):
            job = run_job(ImportJob.objects.get())

        self.assertEqual(job.status, ImportJob.Status.WAITING_FOR_KEY)
        self.assertIn("No LLM key", job.error)
        self.assertEqual(self.client.get("/api/export/labels.csv").status_code, 503)

    def test_bad_key_or_model_fails_the_job_with_the_reason(self):
        llm = FakeLLM()
        llm.complete_json = mock.Mock(side_effect=LLMConfigError("gemini rejected the request (404)"))
        job = import_and_run(self, llm)

        self.assertEqual(job.status, ImportJob.Status.FAILED)
        self.assertIn("404", job.error)
        self.assertEqual(self.client.get("/api/export/labels.csv").status_code, 503)

    def test_parse_json_accepts_fenced_output(self):
        self.assertEqual(parse_json('Sure!\n```json\n{"a": 1}\n```'), {"a": 1})


class ExportTests(TestCase):
    def test_export_is_202_until_the_job_is_done(self):
        self.assertEqual(self.client.get("/api/export/labels.csv").status_code, 404)  # nothing imported
        self.client.post("/api/import", {"file": csv_file()})
        self.assertEqual(self.client.get("/api/export/labels.csv").status_code, 202)

    def test_export_has_the_exact_shape(self):
        import_and_run(self, FakeLLM())
        resp = self.client.get("/api/export/labels.csv")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "text/csv; charset=utf-8")
        rows = read_export(resp)
        self.assertEqual(rows[0], ["review_id", "theme", "sub_theme", "sentiment"])
        self.assertEqual(sorted(rows[1:]), [
            ["T-1", "Delivery", "Rider Behaviour", "negative"],
            ["T-1", "Food Quality", "Temperature", "negative"],
            ["T-2", "Delivery", "Delivery Time", "positive"],
            ["T-3", "NONE", "NONE", "neutral"],
            ["T-4", "Customer Support", "Refunds", "negative"],
        ])

    def test_one_row_per_review_and_theme(self):
        import_and_run(self, FakeLLM())
        review = Review.objects.get(review_id="T-2")
        # Even if a review ends up with two sub-themes of one theme, the export keeps one row for that theme.
        Mention.objects.create(review=review, sub_theme=SubTheme.objects.get(name="Rider Behaviour"),
                               sentiment="negative")
        rows = [r for r in read_export(self.client.get("/api/export/labels.csv")) if r[0] == "T-2"]

        self.assertEqual(rows, [["T-2", "Delivery", "Delivery Time", "negative"]])

    def test_failed_reviews_are_left_out(self):
        import_and_run(self, FakeLLM(fail_ids={"T-4"}))
        ids = {r[0] for r in read_export(self.client.get("/api/export/labels.csv"))[1:]}
        self.assertEqual(ids, {"T-1", "T-2", "T-3"})
