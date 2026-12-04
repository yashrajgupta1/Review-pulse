from rest_framework import serializers

from .models import ImportJob, Mention, Review


class MentionSerializer(serializers.ModelSerializer):
    theme_id = serializers.IntegerField(source="sub_theme.theme_id")
    theme = serializers.CharField(source="sub_theme.theme.name")
    sub_theme_id = serializers.IntegerField(source="sub_theme.id")
    sub_theme = serializers.CharField(source="sub_theme.name")

    class Meta:
        model = Mention
        fields = ["theme_id", "theme", "sub_theme_id", "sub_theme", "sentiment"]


class ReviewSerializer(serializers.ModelSerializer):
    mentions = MentionSerializer(many=True, read_only=True)

    class Meta:
        model = Review
        fields = ["review_id", "date", "city", "platform", "rating", "text", "status", "mentions"]


class ImportJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportJob
        fields = ["id", "file_name", "status", "total_reviews", "processed_reviews", "failed_reviews",
                  "error", "created_at", "started_at", "finished_at"]
