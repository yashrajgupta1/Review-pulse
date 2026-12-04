from django.urls import path

from . import views

urlpatterns = [
    # fixed by the brief
    path("health", views.health),
    path("import", views.import_reviews),
    path("export/labels.csv", views.export_labels),
    path("ask", views.ask),
    # used by the dashboard
    path("status", views.app_status),
    path("jobs/<int:job_id>/retry", views.retry_job),
    path("themes", views.themes),
    path("filters", views.filters),
    path("changes", views.changes),
    path("trend", views.trend),
    path("reviews", views.reviews),
]
