from django.test import TestCase, override_settings

from reviews.models import ImportJob, Review

from .helpers import CSV_HEADER, csv_file


class ImportTests(TestCase):
    def test_import_stores_reviews_and_queues_a_job(self):
        resp = self.client.post("/api/import", {"file": csv_file()})

        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["imported"], 4)
        self.assertEqual(Review.objects.count(), 4)
        job = ImportJob.objects.get()
        self.assertEqual(job.status, ImportJob.Status.QUEUED)
        self.assertEqual(job.total_reviews, 4)
        review = Review.objects.get(review_id="T-1")
        self.assertEqual((review.city, review.platform, review.rating), ("Pune", "android", 1))
        self.assertEqual(str(review.date), "2026-09-03")
        self.assertEqual(review.text, "Food was cold and the rider was rude.")

    def test_missing_column_is_rejected_with_a_clear_message(self):
        resp = self.client.post("/api/import", {"file": csv_file("review_id,review_text\nX-1,hello\n")})

        self.assertEqual(resp.status_code, 400)
        self.assertIn("Missing column(s): date, city, platform, rating", resp.json()["detail"])
        self.assertEqual(Review.objects.count(), 0)

    def test_missing_file_field(self):
        self.assertEqual(self.client.post("/api/import", {}).status_code, 400)

    def test_duplicates_and_bad_values_are_handled(self):
        text = CSV_HEADER + (
            "D-1,2026-10-01,Pune,Android,4,first\n"
            "D-1,2026-10-01,Pune,android,4,same id again\n"
            "D-2,not-a-date,Delhi,ios,nine,bad date and rating\n"
            ",2026-10-01,Delhi,ios,3,no id\n"
        )
        resp = self.client.post("/api/import", {"file": csv_file(text)})

        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["imported"], 2)
        reasons = sorted(s["reason"] for s in resp.json()["skipped"])
        self.assertEqual(reasons, ["duplicate review_id", "missing review_id"])
        self.assertEqual(Review.objects.get(review_id="D-1").platform, "android")  # normalised
        bad = Review.objects.get(review_id="D-2")
        self.assertIsNone(bad.date)
        self.assertIsNone(bad.rating)

    def test_reimporting_the_same_reviews_adds_nothing(self):
        self.client.post("/api/import", {"file": csv_file()})
        resp = self.client.post("/api/import", {"file": csv_file()})

        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Review.objects.count(), 4)

    @override_settings(MAX_IMPORT_ROWS=2)
    def test_row_limit(self):
        resp = self.client.post("/api/import", {"file": csv_file()})

        self.assertEqual(resp.status_code, 400)
        self.assertIn("limit is 2", resp.json()["detail"])

    def test_handles_utf8_bom_and_emoji(self):
        text = "﻿" + CSV_HEADER + "E-1,2026-10-01,Pune,ios,5,👍\n"
        resp = self.client.post("/api/import", {"file": csv_file(text)})

        self.assertEqual(resp.status_code, 202)
        self.assertEqual(Review.objects.get().text, "👍")
