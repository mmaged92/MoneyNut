from django.core.management.base import BaseCommand

from invest import prices


class Command(BaseCommand):
    help = "Fetch today's ETF and stock prices (daily after 5 PM; --force to fetch now)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true")

    def handle(self, *args, **options):
        if not options["force"] and not prices.due():
            self.stdout.write("investments: not due yet")
            return
        self.stdout.write("investments: " + prices.update_all(force=options["force"]))
