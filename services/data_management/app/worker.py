"""Celery application. Pipeline jobs are added in delivery step 5."""

from celery import Celery
from celery.signals import setup_logging

from app.config import load_settings
from app.logs import configure_logging

settings = load_settings()
celery_app = Celery("data_management", broker=settings.redis_url.get_secret_value())
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    broker_connection_retry_on_startup=True,
)


@setup_logging.connect
def _json_logs(**_) -> None:
    configure_logging()
