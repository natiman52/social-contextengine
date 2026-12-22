from celery import shared_task

from apps.studio.services import synthesize_pending as run_synthesize


@shared_task(name="apps.studio.tasks.synthesize_pending")
def synthesize_pending():
    return run_synthesize()
