import time

from django.core.management.base import BaseCommand, CommandError

from apps.publishing.models import PublisherAccount
from apps.publishing.x_oauth_flow import default_redirect_uri, start_x_oauth


class Command(BaseCommand):
    help = (
        "Start X OAuth 2.0 PKCE for a publisher account. "
        "Open the printed URL, approve access, and wait for the callback to save tokens."
    )

    def add_arguments(self, parser):
        parser.add_argument("--account", required=True, help="PublisherAccount account_key.")
        parser.add_argument(
            "--redirect-uri",
            default="",
            help="Must match the callback URL registered on the X app.",
        )
        parser.add_argument(
            "--wait",
            type=int,
            default=180,
            help="Seconds to wait for the callback to store tokens.",
        )

    def handle(self, *args, **options):
        try:
            account = PublisherAccount.objects.get(account_key=options["account"], plugin_type="x")
        except PublisherAccount.DoesNotExist as exc:
            raise CommandError(f"No X account named {options['account']}") from exc
        redirect_uri = options["redirect_uri"] or default_redirect_uri()
        try:
            authorize_url = start_x_oauth(account, redirect_uri=redirect_uri)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Register this callback URL on the X app:")
        self.stdout.write(redirect_uri)
        self.stdout.write("Open this URL, sign in, and approve the app:")
        self.stdout.write(authorize_url)
        deadline = time.time() + max(0, options["wait"])
        while time.time() < deadline:
            account.refresh_from_db()
            token = (account.credentials or {}).get("access_token")
            if token:
                self.stdout.write(self.style.SUCCESS(f"Connected {account.account_key}."))
                return
            time.sleep(2)
        raise CommandError("Timed out waiting for the X callback to save tokens.")
