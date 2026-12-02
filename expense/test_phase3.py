"""Tests for upcoming bills, comparisons, forecast, insights page and splitting."""
import json
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from saving.models import expectedIncome
from target.models import budget_target, categories_table
from trans.models import trans

from . import insights
from .test_review import TEST_STORAGES, register


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class Phase3Tests(TestCase):
    def setUp(self):
        self.user = register(self.client, "gil")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                               Starting_balance=1000, Starting_balance_date=date(2025, 1, 1))
        self.cat = lambda n: categories_table.objects.get(user_id=self.user, categories_name=n)
        self.today = date.today()

    def add(self, desc, when, amount, cat="subscription", io="expense"):
        c = self.cat(cat)
        return trans.objects.create(user_id=self.user, description=desc, date=when, amount=amount, category_id=c,
                                    main_category_id=c.main_category_id, IO=io, Accounts_id=self.account)

    def test_active_monthly_bill_is_upcoming_and_stopped_one_is_not(self):
        for i in range(1, 5):
            self.add("NETFLIX.COM 866", self.today - timedelta(days=30 * i - 10), 16.49)
            self.add("OLDGYM MEMBERSHIP", self.today - timedelta(days=200 + 30 * i), 40)
        bills = insights.upcoming_bills(self.user, days=30)
        self.assertEqual([b["merchant"] for b in bills], ["netflix"])
        self.assertEqual(bills[0]["due"], self.today + timedelta(days=10))  # last charge 20 days ago + monthly

    def test_spending_vs_usual_compares_same_point_in_month(self):
        first = self.today.replace(day=1)
        from dateutil.relativedelta import relativedelta
        for m in (1, 2, 3):
            self.add("SAFEWAY", first - relativedelta(months=m), 300, "groceries")
        self.add("SAFEWAY", first, 500, "groceries")
        row = next(r for r in insights.spending_vs_usual(self.user) if r["category"] == "groceries")
        self.assertEqual(row["usual_month"], 300)
        self.assertGreater(row["difference"], 0)

    def test_forecast_adds_income_and_subtracts_budget(self):
        last = (self.today.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        if self.today < last:
            expectedIncome.objects.create(user_id=self.user, frequency="monthly", Expected_income=2000, date=last)
        budget_target.objects.create(user_id=self.user, frequency="monthly", category_id=self.cat("groceries"),
                                     target=400, date=self.today.replace(day=1))
        f = insights.month_forecast(self.user)
        self.assertEqual(f["today"], 1000)
        self.assertEqual(f["budget_left"], 400)
        self.assertEqual(f["end_of_month"], 1000 + f["income_left"] - f["bills_left"] - 400)

    def test_insights_page_and_dashboard_banner(self):
        for i in range(1, 5):
            self.add("NETFLIX.COM 866", self.today - timedelta(days=30 * i - 3), 16.49)
        r = self.client.get("/expense/insights/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Netflix")
        self.assertContains(r, "forecast")
        dash = self.client.get("/expense/dashboard/")
        self.assertContains(dash, "due this week")
        self.assertContains(dash, "Netflix")

    def test_split_must_add_up_and_keeps_total(self):
        t = self.add("COSTCO", self.today, Decimal("200.00"), "groceries")
        bad = self.client.post("/trans/split/", json.dumps({"transaction_id": t.id, "parts": [
            {"amount": "150", "category": "groceries"}, {"amount": "40", "category": "home improvement"}]}),
            content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post("/trans/split/", json.dumps({"transaction_id": t.id, "parts": [
            {"amount": "150", "category": "groceries"}, {"amount": "50", "category": "home improvement"}]}),
            content_type="application/json")
        self.assertEqual(ok.status_code, 200)
        rows = trans.objects.filter(user_id=self.user, description="COSTCO")
        self.assertEqual(sum(r.amount for r in rows), Decimal("200.00"))
        self.assertEqual(sorted(r.category_id.categories_name for r in rows), ["groceries", "home improvement"])

    def test_cannot_split_someone_elses_transaction(self):
        t = self.add("COSTCO", self.today, 200, "groceries")
        other = self.client_class()
        register(other, "hal")
        r = other.post("/trans/split/", json.dumps({"transaction_id": t.id, "parts": [
            {"amount": "100", "category": "groceries"}, {"amount": "100", "category": "gas"}]}), content_type="application/json")
        self.assertEqual(r.status_code, 404)
