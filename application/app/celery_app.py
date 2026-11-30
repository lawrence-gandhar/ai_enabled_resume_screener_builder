from service_kit.worker import create_celery

from app.config import Settings


def create_celery_app(settings: Settings):
    return create_celery(
        "resume_screener", settings.redis_url.get_secret_value(),
        worker_prefetch_multiplier=1, task_ignore_result=True,
        # Longer than any job, so a slow model does not cause a second delivery.
        broker_transport_options={"visibility_timeout": 6 * 60 * 60},
        broker_connection_timeout=5, task_publish_retry=False,
    )
