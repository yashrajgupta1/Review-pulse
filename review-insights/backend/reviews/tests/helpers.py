import json

from django.core.files.uploadedfile import SimpleUploadedFile

CSV_HEADER = "review_id,date,city,platform,rating,review_text\n"

SAMPLE_CSV = CSV_HEADER + (
    'T-1,2026-09-03,Pune,android,1,"Food was cold and the rider was rude."\n'
    "T-2,2026-10-05,Delhi,ios,5,Super quick delivery. Loved it\n"
    "T-3,2026-10-07,Pune,android,2,👍\n"
    'T-4,2026-10-09,Mumbai,ios,1,"Refund still not received after 10 days."\n'
)


def csv_file(text=SAMPLE_CSV, name="reviews.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


class FakeLLM:
    """Stands in for the real LLM. Answers by prompt type with canned, keyword-based JSON."""

    provider, model = "fake", "fake-model"

    THEMES = {"themes": [
        {"name": "Delivery", "description": "Getting the order to the door",
         "sub_themes": [{"name": "Delivery Time", "description": "speed"},
                        {"name": "Rider Behaviour", "description": "the rider"}]},
        {"name": "Food Quality", "description": "The food itself",
         "sub_themes": [{"name": "Temperature", "description": "hot or cold"}]},
    ]}

    def __init__(self, plan=None, fail_ids=()):
        self.calls = []
        self.plan = plan or {}
        self.fail_ids = set(fail_ids)  # review ids the fake "forgets" to answer

    def complete_json(self, system, user):
        self.calls.append(system[:40])
        if "two-level list of topics" in system:
            return self.THEMES
        if "database query plan" in system:
            return self.plan
        reviews = json.loads(user.split("\n", 1)[1])
        results = []
        for r in reviews:
            if r["id"] in self.fail_ids:
                continue
            text, topics = r["text"].lower(), []
            if "cold" in text:
                topics.append({"theme": "Food Quality", "sub_theme": "Temperature", "sentiment": "negative"})
            if "rude" in text:
                topics.append({"theme": "Delivery", "sub_theme": "Rider Behaviour", "sentiment": "negative"})
            if "quick" in text:
                topics.append({"theme": "delivery", "sub_theme": "delivery time", "sentiment": "positive"})
            if "refund" in text:  # not in the list: the model adds a new topic
                topics.append({"theme": "Customer Support", "sub_theme": "Refunds", "sentiment": "negative",
                               "new": True})
            results.append({"id": r["id"], "topics": topics})
        return {"results": results}
