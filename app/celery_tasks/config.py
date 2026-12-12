import os

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379")
CELERY_TIMEZONE = "Europe/Moscow"

TESSERACT_TASK_RETRY_COUNTDOWN = 30
TESSERACT_MAX_RETRIES = 1
TESSERACT_TASK_SOFT_TIME_LIMIT = 120
TESSERACT_CONFIG = {
    "lang": "rus+eng",
    "config": "--psm 6",
}
