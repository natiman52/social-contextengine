from django.core.management.base import BaseCommand

from apps.publishing.tasks import refresh_expiring_linkedin_tokens


class Command(BaseCommand):
    help = (
        "Refresh LinkedIn tokens that expire within 5 minutes, "
        "the same work as the refresh_expiring_linkedin_tokens Celery task."
    )

    def handle(self, *args, **options):
        refresh_expiring_linkedin_tokens.run()
        self.stdout.write(self.style.SUCCESS("LinkedIn token refresh finished."))
