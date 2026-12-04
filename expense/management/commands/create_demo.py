import os

from django.core.management.base import BaseCommand, CommandError

from budgetapp import demo


class Command(BaseCommand):
    help = "Create or rebuild the demo login with sample data"

    def add_arguments(self, parser):
        parser.add_argument("--username", default=os.environ.get("DEMO_USERNAME", "demo"))

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("Set DEMO_PASSWORD (the add-on's demo_password option)")
        try:
            user = demo.build(options["username"], password)
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"Demo account '{user.username}' rebuilt with sample data")
