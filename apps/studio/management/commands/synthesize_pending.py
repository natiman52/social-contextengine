from django.core.management.base import BaseCommand

from apps.studio.tasks import synthesize_pending


class Command(BaseCommand):
    help = "Synthesize unbundled items now, the same work as the synthesize_pending Celery task."

    def handle(self, *args, **options):
        created = synthesize_pending.run()
        self.stdout.write(self.style.SUCCESS(f"Created {created} draft(s), one per account."))
