import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-secret")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "reviews",
]
MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {"default": dj_database_url.config(default="sqlite:///" + str(BASE_DIR / "db.sqlite3"))}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
APPEND_SLASH = False  # the fixed API paths have no trailing slash
REST_FRAMEWORK = {
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"reviews": {"handlers": ["console"], "level": "INFO"}},
}

# --- Review import / analysis -------------------------------------------------
MAX_IMPORT_ROWS = int(os.environ.get("MAX_IMPORT_ROWS") or 1000)
LLM_BATCH_SIZE = int(os.environ.get("LLM_BATCH_SIZE") or 20)          # reviews per labelling call
LLM_CONCURRENCY = int(os.environ.get("LLM_CONCURRENCY") or 3)         # labelling calls in parallel
DISCOVERY_SAMPLE_SIZE = int(os.environ.get("DISCOVERY_SAMPLE_SIZE") or 300)  # reviews shown when building themes

# LLM keys are read in reviews/llm.py (so tests can change them). This flag is only for /api/health.
LLM_KEY_NAMES = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"]
LLM_CONFIGURED = any(os.environ.get(k) for k in LLM_KEY_NAMES)
