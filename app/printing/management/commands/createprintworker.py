"""Provision or rotate a Windows print-worker token."""

import secrets

from django.core.management.base import BaseCommand, CommandError

from printing.models import PrintWorker


class Command(BaseCommand):
    help = "Create a print worker or rotate its token; display the token once."

    def add_arguments(self, parser) -> None:
        parser.add_argument("name", help="Stable worker name, such as print-station-01")
        parser.add_argument(
            "--rotate",
            action="store_true",
            help="Replace the token for an existing worker.",
        )

    def handle(self, *args, **options) -> None:
        name = options["name"].strip()
        if not name:
            raise CommandError("Worker name cannot be empty.")

        worker, created = PrintWorker.objects.get_or_create(name=name)
        if not created and not options["rotate"]:
            raise CommandError(
                f"Print worker {name!r} already exists; pass --rotate to replace its token."
            )

        token = secrets.token_urlsafe(32)
        worker.set_token(token)
        worker.save(update_fields=("token_hash",))

        action = "Created" if created else "Rotated"
        self.stdout.write(self.style.SUCCESS(f"{action} print worker: {worker.name}"))
        self.stdout.write(f"Worker token (shown once): {token}")
