from unittest import mock

from django.test import TestCase

from reviews.ask import execute_plan
from reviews.models import ImportJob, SubTheme
from reviews.pipeline import run_job

from .helpers import FakeLLM, csv_file


class DashboardTests(TestCase):
    def setUp(self):
        self.client.post("/api/import", {"file": csv_file()})
        run_job(ImportJob.objects.get(), client=FakeLLM())

    def test_theme_counts_and_sentiment_split(self):
        data = self.client.get("/api/themes").json()

        self.assertEqual(data["total_reviews"], 4)
        self.assertEqual(data["no_content_reviews"], 1)
        delivery = next(t for t in data["themes"] if t["name"] == "Delivery")
        self.assertEqual((delivery["reviews"], delivery["negative"], delivery["positive"]), (2, 1, 1))

    def test_filters_change_the_counts(self):
        data = self.client.get("/api/themes", {"city": "Pune"}).json()
        self.assertEqual(data["total_reviews"], 2)
        self.assertEqual({t["name"] for t in data["themes"]}, {"Delivery", "Food Quality"})

    def test_drill_down_returns_the_reviews_behind_a_number(self):
        delivery = SubTheme.objects.get(name="Delivery Time").theme
        resp = self.client.get("/api/reviews", {"theme": delivery.id, "sentiment": "negative"}).json()

        self.assertEqual(resp["count"], 1)
        self.assertEqual(resp["results"][0]["review_id"], "T-1")
        self.assertEqual(len(resp["results"][0]["mentions"]), 2)

    def test_what_changed_compares_with_previous_month(self):
        data = self.client.get("/api/changes").json()
        self.assertEqual((data["month"], data["previous_month"]), ("2026-10", "2026-09"))

    def test_status_reports_missing_key(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            data = self.client.get("/api/status").json()
        self.assertFalse(data["llm"]["configured"])


class AskTests(TestCase):
    def setUp(self):
        self.client.post("/api/import", {"file": csv_file()})
        run_job(ImportJob.objects.get(), client=FakeLLM())

    def test_numbers_come_from_the_database(self):
        result = execute_plan({"answerable": True, "theme": "Delivery", "sentiment": None})

        self.assertEqual(result["answer"], "2 of 4 reviews (50.0%) mention Delivery. 1 negative, 1 positive.")
        self.assertEqual(set(result["evidence_review_ids"]), {"T-1", "T-2"})

    def test_grouped_answer(self):
        result = execute_plan({"sentiment": "negative", "group_by": "city"})
        self.assertEqual(result["answer"],
                         "Reviews that complain about something, by city (highest first): Mumbai 1; Pune 1.")

    def test_unknown_topic_says_so(self):
        result = execute_plan({"answerable": True, "sub_theme": "Hygiene"})
        self.assertIn("no topic called 'Hygiene'", result["answer"])
        self.assertEqual(result["evidence_review_ids"], [])

    def test_unanswerable_question(self):
        result = execute_plan({"answerable": False, "reason": "Reviews don't mention salaries."})
        self.assertEqual(result["answer"], "I can't answer that from the review data. Reviews don't mention salaries.")

    def test_ask_endpoint_uses_the_plan_from_the_llm(self):
        fake = FakeLLM(plan={"answerable": True, "sub_theme": "Refunds"})
        with mock.patch("reviews.views.get_client", return_value=fake):
            resp = self.client.post("/api/ask", {"question": "How many people talk about refunds?"},
                                    content_type="application/json")

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["answer"].startswith("1 of 4 reviews (25.0%) mention Refunds"))
        self.assertEqual(resp.json()["evidence_review_ids"], ["T-4"])
