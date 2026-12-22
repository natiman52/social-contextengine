import asyncio
import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from apps.core.secrets import resolve_secrets
from apps.publishing.models import PublisherAccount
from plugins.publishers.telegram_userbot import finish_login, start_login


class Command(BaseCommand):
    help = (
        "Log in a Telegram user account and store a Telethon session on a publisher account. "
        "The user must be able to post in the destination channel."
    )

    def add_arguments(self, parser):
        parser.add_argument("--account", required=True, help="PublisherAccount account_key.")
        parser.add_argument("--api-id", default="", help="Telegram api_id from https://my.telegram.org.")
        parser.add_argument("--api-hash", default="", help="Telegram api_hash from https://my.telegram.org.")
        parser.add_argument("--phone", default="", help="Phone number in international format, e.g. +251...")
        parser.add_argument("--code", default="", help="Login code from Telegram. Omit to be prompted.")
        parser.add_argument("--password", default="", help="2FA password if the account has one.")
        parser.add_argument(
            "--session",
            default="",
            help="Existing Telethon StringSession. Skips the phone login when set.",
        )

    def handle(self, *args, **options):
        try:
            account = PublisherAccount.objects.get(account_key=options["account"], plugin_type="telegram")
        except PublisherAccount.DoesNotExist as exc:
            raise CommandError(f"No Telegram account named {options['account']}") from exc

        stored = dict(account.credentials or {})
        resolved = {}
        try:
            resolved = resolve_secrets(stored)
        except KeyError:
            resolved = dict(stored)

        api_id = (options["api_id"] or resolved.get("api_id") or os.environ.get("TG_API_ID") or "").strip()
        api_hash = (
            options["api_hash"] or resolved.get("api_hash") or os.environ.get("TG_API_HASH") or ""
        ).strip()
        if not api_id or not api_hash:
            raise CommandError("Set --api-id and --api-hash, or TG_API_ID and TG_API_HASH.")

        stored["api_id"] = str(api_id)
        stored["api_hash"] = api_hash if not str(stored.get("api_hash") or "").startswith("env:") else stored["api_hash"]
        if options["api_hash"]:
            stored["api_hash"] = options["api_hash"]
        elif not stored.get("api_hash"):
            stored["api_hash"] = api_hash

        session = (options["session"] or "").strip()
        label = ""
        if session:
            stored["session_string"] = session
        else:
            phone = (options["phone"] or input("Telegram phone (+countrycode): ")).strip()
            if not phone:
                raise CommandError("A phone number is required.")
            try:
                session, label = asyncio.run(
                    self._interactive_login(
                        api_id=int(api_id),
                        api_hash=api_hash,
                        phone=phone,
                        code=options["code"],
                        password=options["password"],
                    )
                )
            except Exception as exc:
                raise CommandError(str(exc)) from exc
            stored["session_string"] = session
            stored["userbot_label"] = label

        account.credentials = stored
        account.save(update_fields=["credentials", "updated_at"])
        who = f" as {label}" if label else ""
        self.stdout.write(self.style.SUCCESS(f"Saved Telegram userbot session on {account.account_key}{who}."))

    async def _interactive_login(self, *, api_id: int, api_hash: str, phone: str, code: str, password: str):
        client = await start_login(api_id=api_id, api_hash=api_hash, phone=phone)
        if not code:
            code = input("Telegram login code: ").strip()
        if not password:
            password = getpass.getpass("2FA password (leave empty if none): ")
        return await finish_login(client, phone=phone, code=code, password=password)
