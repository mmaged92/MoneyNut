from django.core.management.base import BaseCommand

from userprofile.notify import email_configured, run_all


class Command(BaseCommand):
    help = "Send MoneyNut email notifications that are due"

    def handle(self, *args, **options):
        if not email_configured():
            self.stdout.write("Email not configured (email_host_user / email_host_password); skipping notifications")
            return
        self.stdout.write(f"Notifications sent: {run_all()}")
