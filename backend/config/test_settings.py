"""Local-only settings for Django's isolated PostgreSQL test database."""

import os

from .settings import *


SECRET_KEY = "wastevision-tests-only"
DEBUG = True
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# Use local PostgreSQL regardless of DATABASE_URL; credentials match docker-compose.yml.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "garbage_classifier_db",
        "USER": "gc_user",
        "PASSWORD": "gc_password",
        "HOST": "127.0.0.1",
        "PORT": os.environ.get("TEST_DB_PORT", "5432"),
        "TEST": {"NAME": "test_wastevision"},
    }
}

MODAL_INFERENCE_URL = "http://127.0.0.1:1/inference"
GEMINI_API_KEY = "test-key"
AWS_ACCESS_KEY_ID = "test-key"
AWS_SECRET_ACCESS_KEY = "test-secret"
AWS_STORAGE_BUCKET_NAME = "wastevision-tests"
AWS_S3_REGION_NAME = "us-east-1"
AWS_S3_ENDPOINT_URL = "http://127.0.0.1:1"

