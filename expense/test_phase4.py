"""Tests for Home Assistant sensors."""
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from target.models import budget_target, categories_table
from trans.models import trans

from . import ha_sensors
from .test_review import TEST_STORAGES, register


class FakeHA(BaseHTTPRequestHandler):
    received = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeHA.received[self.path] = (self.headers["Authorization"], body)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class HASensorTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "ivy")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                               Starting_balance=500, Starting_balance_date=date(2025, 1, 1))
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        today = date.today()
        trans.objects.create(user_id=self.user, description="SAFEWAY", date=today.replace(day=1), amount=300,
                             category_id=g, main_category_id=g.main_category_id, IO="expense", Accounts_id=self.account)
        budget_target.objects.create(user_id=self.user, frequency="monthly", category_id=g, target=200, date=today.replace(day=1))
        s = categories_table.objects.get(user_id=self.user, categories_name="subscription")
        for i in range(1, 5):
            trans.objects.create(user_id=self.user, description="NETFLIX.COM", date=today - timedelta(days=30 * i - 3),
                                 amount=16.49, category_id=s, IO="expense", Accounts_id=self.account)

    def test_summary_numbers(self):
        s = ha_sensors.summary(self.user)
        self.assertEqual(s["budget_status"], "Over budget")
        self.assertGreaterEqual(s["spent_this_month"], 300)
        self.assertEqual(s["budget_left"], round(200 - s["spent_this_month"], 2))
        self.assertEqual(s["next_bill"]["merchant"], "netflix")
        self.assertEqual(ha_sensors.pick_user(), self.user)

    def test_push_sends_all_sensors_with_token(self):
        server = HTTPServer(("127.0.0.1", 0), FakeHA)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            states = ha_sensors.sensor_states(ha_sensors.summary(self.user))
            n = ha_sensors.push(states, token="abc", base=f"http://127.0.0.1:{server.server_port}/core/api")
        finally:
            server.shutdown()
        self.assertEqual(n, 6)
        auth, body = FakeHA.received["/core/api/states/sensor.moneynut_budget_status"]
        self.assertEqual(auth, "Bearer abc")
        self.assertEqual(body["state"], "Over budget")
        _, bill = FakeHA.received["/core/api/states/sensor.moneynut_next_bill"]
        self.assertEqual(bill["state"], "Netflix")
        self.assertEqual(bill["attributes"]["days_until_due"], 3)  # last charge 27 days ago, monthly

    def test_command_without_token_fails_clearly(self):
        with self.assertRaisesMessage(RuntimeError, "SUPERVISOR_TOKEN"):
            call_command("push_ha_sensors")
