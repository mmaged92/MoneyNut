"""Tests for recurring income detection, unusual charges and email notifications."""
import json
from datetime import date, timedelta

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from saving.models import expectedIncome
from target.models import categories_table
from trans import alerts
from trans.models import FileMapping, trans
from userprofile import notify
from userprofile.models import NotificationEmail, UserProfile

from .test_review import TEST_STORAGES, register

EMAIL = dict(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_HOST_USER="me@gmail.com",
             EMAIL_HOST_PASSWORD="x", DEFAULT_FROM_EMAIL="MoneyNut <me@gmail.com>")


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True, **EMAIL)
class AlertsIncomeTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "lee")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                               Starting_balance=0, Starting_balance_date=date(2025, 1, 1))
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date", Amount_header_name="Amount",
                                   Description_header_name="Description")
        self.today = date.today()
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        for i in range(6):
            trans.objects.create(user_id=self.user, description=f"SAFEWAY #{i}", date=self.today - timedelta(days=60 + i),
                                 amount=80, category_id=g, main_category_id=g.main_category_id, IO="expense", Accounts_id=self.account)

    # ---------- income
    def add_pay(self):
        inc = categories_table.objects.get(user_id=self.user, categories_name="income")
        d = self.today - timedelta(days=2)
        for i in range(6):
            trans.objects.create(user_id=self.user, description="Direct deposit from ALTA HEALTH SERV",
                                 date=d - timedelta(days=14 * i), amount=2500, category_id=inc, IO="income", Accounts_id=self.account)

    def test_detect_and_add_recurring_income(self):
        self.add_pay()
        page = self.client.get("/saving/income")
        self.assertContains(page, "Recurring income found in your statements")
        self.assertContains(page, "Alta Health")
        self.client.post("/saving/income/add_detected", {"key": "alta health"})
        rows = expectedIncome.objects.filter(user_id=self.user)
        self.assertGreaterEqual(rows.count(), 25)  # every 2 weeks for 12 months
        self.assertEqual(rows.order_by('date').first().date, self.today + timedelta(days=12))
        self.assertEqual(set(rows.values_list('frequency', flat=True)), {"bi-weekly"})
        self.client.post("/saving/income/add_detected", {"key": "alta health"})  # no duplicates
        self.assertEqual(expectedIncome.objects.filter(user_id=self.user).count(), rows.count())
        self.assertContains(self.client.get("/saving/income"), "✓ Added")

    # ---------- unusual charges
    def test_assess_rules(self):
        h = alerts.History([("SAFEWAY #1", 80)] * 5)
        self.assertEqual(alerts.assess("COINBASE INC", 50, h)[0], "warn")
        self.assertEqual(alerts.assess("NEWSHOP 123", 0.99, h)[0], "warn")
        self.assertEqual(alerts.assess("NEWSHOP 123", 400, h)[0], "warn")
        self.assertEqual(alerts.assess("NEWSHOP 123", 30, h)[0], "new")
        self.assertEqual(alerts.assess("SAFEWAY #9", 85, h)[0], "")
        self.assertEqual(alerts.assess("SAFEWAY #9", 400, h)[0], "warn")
        self.assertEqual(alerts.assess("Transfer to savings", 5000, h, "transfer")[0], "")

    def test_import_flags_and_clear(self):
        self.client.post("/trans/", {"input_type": "file_upload", "card_type": "Debit", "account_name": "Main",
                                     "file_path": SimpleUploadedFile("b.csv", (
                                         b"Date,Description,Amount\n"
                                         b"11/20/2026,SAFEWAY #12,-75\n"
                                         b"11/20/2026,GIFT CARD MALL,-300\n"
                                         b"11/21/2026,LITTLE BAKERY,-12\n"), content_type="text/csv")})
        by_desc = {t.description: t for t in trans.objects.filter(user_id=self.user, date__month=11, date__year=2026)}
        self.assertEqual(by_desc["SAFEWAY #12"].alert_level, "")
        self.assertEqual(by_desc["GIFT CARD MALL"].alert_level, "warn")
        self.assertEqual(by_desc["LITTLE BAKERY"].alert_level, "new")
        rows = {r["Description"]: r for r in self.client.get("/trans/all/").json()}
        self.assertEqual(rows["GIFT CARD MALL"]["alert"], "warn")
        self.client.post("/trans/alerts/clear/", json.dumps({"ids": [by_desc["GIFT CARD MALL"].id]}), content_type="application/json")
        rows = {r["Description"]: r for r in self.client.get("/trans/all/").json()}
        self.assertEqual(rows["GIFT CARD MALL"]["alert"], "")

    def test_scan_recent_only_checks_last_30_days(self):
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        trans.objects.create(user_id=self.user, description="SAFEWAY #77", date=self.today - timedelta(days=1), amount=900,
                             category_id=g, IO="expense", Accounts_id=self.account)
        n = self.client.post("/trans/alerts/scan/").json()["flagged"]
        self.assertEqual(n, 1)
        self.assertIn("usual amount", trans.objects.get(description="SAFEWAY #77").alert_reason)

    # ---------- email notifications
    def test_settings_page_add_remove_and_test_email(self):
        self.client.post("/profile/notifications/", {"action": "add", "email": "Me@Example.com"})
        self.client.post("/profile/notifications/", {"action": "add", "email": "not-an-email"})
        self.assertEqual(list(NotificationEmail.objects.values_list("email", flat=True)), ["me@example.com"])
        self.client.post("/profile/notifications/", {"action": "test"})
        self.assertEqual(mail.outbox[-1].to, ["me@example.com"])
        # The month's picture travels inside the email (the site is behind a login).
        msg = mail.outbox[-1]
        self.assertIn('src="cid:moneynut-month"', msg.alternatives[0][0])
        raw = msg.message()
        self.assertEqual(raw.get_content_type(), "multipart/related")
        self.assertEqual([p["Content-ID"] for p in raw.walk() if p.get_content_type() == "image/jpeg"], ["<moneynut-month>"])
        e = NotificationEmail.objects.get()
        self.client.post("/profile/notifications/", {"action": "remove", "id": e.id})
        self.assertFalse(NotificationEmail.objects.exists())

    def test_unusual_digest_sent_once(self):
        NotificationEmail.objects.create(user_id=self.user, email="me@example.com")
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        trans.objects.create(user_id=self.user, description="BITCOIN ATM", date=self.today, amount=500, category_id=g,
                             IO="expense", Accounts_id=self.account, alert_level="warn", alert_reason="Suspicious-looking name")
        self.assertGreaterEqual(notify.run_all(), 1)
        self.assertIn("BITCOIN ATM", mail.outbox[-1].body)
        count = len(mail.outbox)
        notify.run_all()
        self.assertEqual(len(mail.outbox), count)

    def test_new_merchants_can_be_left_out(self):
        NotificationEmail.objects.create(user_id=self.user, email="me@example.com")
        UserProfile.objects.filter(user_id=self.user).update(notify_new_merchants=False, notify_over_budget=False, notify_bills=False)
        trans.objects.create(user_id=self.user, description="LITTLE BAKERY", date=self.today, amount=12, IO="expense",
                             Accounts_id=self.account, alert_level="new", alert_reason="First time")
        self.assertEqual(notify.run_all(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_dashboard_unusual_banner(self):
        trans.objects.filter(user_id=self.user).update(alert_level="warn")
        self.assertContains(self.client.get("/expense/dashboard/"), "unusual charges to check")
