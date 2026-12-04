from django.db import models


class ImportJob(models.Model):
    """One CSV upload, and the background analysis of the reviews it brought in."""

    class Status(models.TextChoices):
        QUEUED = "queued"                    # waiting for the worker
        WAITING_FOR_KEY = "waiting_for_key"  # no LLM key configured; picked up again after a restart with a key
        DISCOVERING = "discovering"          # building the theme list
        LABELLING = "labelling"              # tagging each review
        DONE = "done"
        FAILED = "failed"                    # stopped for a reason a retry won't fix (bad key, unknown model)

    RUNNING = [Status.QUEUED, Status.WAITING_FOR_KEY, Status.DISCOVERING, Status.LABELLING]

    file_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    total_reviews = models.PositiveIntegerField(default=0)
    processed_reviews = models.PositiveIntegerField(default=0)
    failed_reviews = models.PositiveIntegerField(default=0)
    themes_built = models.BooleanField(default=False)  # theme list built/extended for this upload
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Import #{self.pk} ({self.status})"


class Review(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        DONE = "done"
        FAILED = "failed"

    review_id = models.CharField(max_length=64, unique=True)  # id from the CSV, e.g. VAL-00001
    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="reviews")
    date = models.DateField(null=True, blank=True)
    city = models.CharField(max_length=100, blank=True)
    platform = models.CharField(max_length=50, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    text = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    # A review that is DONE but has no mentions is a "no real content" review (exported as NONE).

    class Meta:
        ordering = ["-date", "review_id"]
        indexes = [
            models.Index(fields=["date"]),
            models.Index(fields=["city"]),
            models.Index(fields=["platform"]),
            models.Index(fields=["rating"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return self.review_id


class Theme(models.Model):
    class Source(models.TextChoices):
        DISCOVERED = "discovered"  # proposed when the theme list was built from a sample of reviews
        EMERGED = "emerged"        # added later, while labelling a review nothing else fitted

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.DISCOVERED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SubTheme(models.Model):
    theme = models.ForeignKey(Theme, on_delete=models.CASCADE, related_name="sub_themes")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    source = models.CharField(max_length=20, choices=Theme.Source.choices, default=Theme.Source.DISCOVERED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["theme__name", "name"]
        constraints = [models.UniqueConstraint(fields=["theme", "name"], name="unique_sub_theme_per_theme")]

    def __str__(self):
        return f"{self.theme.name} / {self.name}"


class Mention(models.Model):
    """A review talks about a sub-theme, with a sentiment about that sub-theme only."""

    class Sentiment(models.TextChoices):
        POSITIVE = "positive"
        NEGATIVE = "negative"
        NEUTRAL = "neutral"

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="mentions")
    sub_theme = models.ForeignKey(SubTheme, on_delete=models.CASCADE, related_name="mentions")
    sentiment = models.CharField(max_length=10, choices=Sentiment.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["review", "sub_theme"], name="unique_mention")]
        indexes = [models.Index(fields=["sentiment"])]

    def __str__(self):
        return f"{self.review_id} -> {self.sub_theme} ({self.sentiment})"
