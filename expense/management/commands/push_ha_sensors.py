from django.core.management.base import BaseCommand

from expense.ha_sensors import pick_user, push, sensor_states, summary


class Command(BaseCommand):
    help = "Publish MoneyNut sensors to Home Assistant"

    def add_arguments(self, parser):
        parser.add_argument("--username", default="")

    def handle(self, *args, **options):
        user = pick_user(options["username"])
        if user is None:
            self.stdout.write("No MoneyNut user yet; skipping Home Assistant sensors")
            return
        count = push(sensor_states(summary(user)))
        self.stdout.write(f"Published {count} Home Assistant sensors for {user.username}")
