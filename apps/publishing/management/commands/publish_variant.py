from django.core.management.base import BaseCommand, CommandError

from apps.core.interfaces import TransientPublishError
from apps.publishing.models import PublisherAccount
from apps.publishing.tasks import publish_variant
from apps.studio.models import DraftVariant


class Command(BaseCommand):
    help = "Publish one variant now, the same work as the publish_variant Celery task."

    def add_arguments(self, parser):
        parser.add_argument("--variant", type=int, required=True, help="DraftVariant id.")
        parser.add_argument(
            "--account",
            type=int,
            help="PublisherAccount id. Defaults to the variant's account.",
        )

    def handle(self, *args, **options):
        try:
            variant = DraftVariant.objects.get(pk=options["variant"])
        except DraftVariant.DoesNotExist as exc:
            raise CommandError(f"Variant {options['variant']} does not exist") from exc
        account_id = options["account"] or variant.publisher_account_id
        if not PublisherAccount.objects.filter(pk=account_id).exists():
            raise CommandError(f"Account {account_id} does not exist")
        try:
            result = publish_variant.run(variant.id, account_id)
        except TransientPublishError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(result)
        if result == "failed":
            raise CommandError(f"Publish failed for variant {variant.id}")
