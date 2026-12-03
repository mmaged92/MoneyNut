from django.core.management.base import BaseCommand

from networth import prices


class Command(BaseCommand):
    help = "Fetch today's exchange rates and gold price (nightly; --force to fetch now)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true")

    def handle(self, *args, **options):
        if not options["force"] and not prices.due():
            self.stdout.write("prices: not due yet")
            return
        self.stdout.write("prices: " + prices.update(force=options["force"]))
