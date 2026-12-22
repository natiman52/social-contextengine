from django.core.management.base import BaseCommand, CommandError

from apps.ingestion.models import SourceConfig
from apps.ingestion.services import poll_all_sources


class Command(BaseCommand):
    help = "Poll active sources now, the same work as the poll_all_sources Celery task."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            type=int,
            help="Poll only this SourceConfig id. Includes an inactive source.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Poll even if the source interval has not elapsed.",
        )

    def handle(self, *args, **options):
        source_id = options["source"]
        if source_id is not None and not SourceConfig.objects.filter(pk=source_id).exists():
            raise CommandError(f"Source {source_id} does not exist")
        created = poll_all_sources(source_id=source_id, force=options["force"])
        self.stdout.write(self.style.SUCCESS(f"Stored {created} new item(s)."))
