from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "prixproche",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.scrape"],
)

celery_app.conf.beat_schedule = {
    "scrape-lidl-nightly": {
        "task": "app.tasks.scrape.scrape_chain",
        "schedule": crontab(hour=2, minute=0),
        "args": ["lidl"],
    },
    "scrape-leclerc-nightly": {
        "task": "app.tasks.scrape.scrape_chain",
        "schedule": crontab(hour=2, minute=30),
        "args": ["leclerc"],
    },
    "scrape-carrefour-nightly": {
        "task": "app.tasks.scrape.scrape_chain",
        "schedule": crontab(hour=3, minute=0),
        "args": ["carrefour"],
    },
    "scrape-intermarche-nightly": {
        "task": "app.tasks.scrape.scrape_chain",
        "schedule": crontab(hour=3, minute=30),
        "args": ["intermarche"],
    },
}

celery_app.conf.timezone = "Europe/Paris"
