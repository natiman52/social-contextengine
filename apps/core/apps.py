from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    label = "core"

    def ready(self):
        from apps.core.beat import connect_beat_schedule
        from apps.core.registry import autodiscover
        from config.celery import app as celery_app

        autodiscover()
        celery_app.autodiscover_tasks(force=True)
        connect_beat_schedule()
