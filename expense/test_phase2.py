"""Tests for month/year navigation, CSV column detection, setup checklist, report speed."""
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from accounts.models import Accounts, Bank
from target.models import budget_target, categories_table, main_category
from trans.models import FileMapping, trans
from trans.views import detect_columns

from .test_review import TEST_STORAGES, register


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class Phase2Tests(TestCase):
    def setUp(self):
        self.user = register(self.client, "fay")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing",
                                               account_name="Main", Starting_balance=0, Starting_balance_date=date(2026, 1, 1))

    def test_month_arrows_cross_year_boundary(self):
        self.client.post("/expense/monthly_view", {"year": "2026", "month": "January"})
        r = self.client.post("/expense/monthly_view", {"shift": "-1"})
        self.assertEqual((r.context["selected_year"], r.context["selected_month"]), (2025, "December"))
        r = self.client.post("/expense/monthly_view", {"shift": "1"})
        self.assertEqual((r.context["selected_year"], r.context["selected_month"]), (2026, "January"))
        self.assertContains(r, 'aria-label="Next month"')

    def test_year_picker_survives_empty_choice(self):
        r = self.client.post("/expense/annual_view/annual_actual_view", {"year": ""})
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/expense/annual_view/annual_actual_view", {"shift": "1"})
        self.assertEqual(r.context["selected_year"], date.today().year + 1)

    def test_detect_common_bank_headers(self):
        self.assertEqual(detect_columns(["Transaction Date", "Description", "Amount"]),
                         ("Transaction Date", "Description", "Amount"))
        self.assertEqual(detect_columns(["Date", "Payee", "CAD$"]), ("Date", "Payee", "CAD$"))
        self.assertIsNone(detect_columns(["foo", "bar"]))

    def test_upload_without_mapping_sets_it_up(self):
        r = self.client.post("/trans/", {
            "input_type": "file_upload", "card_type": "Debit", "account_name": "Main",
            "file_path": SimpleUploadedFile("b.csv", b"Posted Date,Description,Amount\n11/01/2026,COSTCO,-50\n", content_type="text/csv")})
        self.assertIn("file_upload_success", r.url)
        self.assertTrue(FileMapping.objects.filter(account_id=self.account, Date_header_name="Posted Date").exists())

    def test_setup_checklist_until_done(self):
        r = self.client.get("/expense/dashboard/")
        self.assertContains(r, "Getting started")
        self.assertContains(r, "Set a monthly budget")

    def test_default_category_spelling(self):
        self.assertTrue(categories_table.objects.filter(user_id=self.user, categories_name="property tax").exists())
        self.assertTrue(main_category.objects.filter(user_id=self.user, category_name="Miscellaneous").exists())

    def test_annual_report_uses_few_queries(self):
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        for m in range(1, 13):
            trans.objects.create(user_id=self.user, description="x", date=date(2026, m, 5), amount=10,
                                 category_id=g, IO="expense", Accounts_id=self.account)
            budget_target.objects.create(user_id=self.user, frequency="monthly", month="March", year="2026",
                                         category_id=g, target=5, date=date(2026, m, 1))
        self.client.post("/expense/annual_view/annual_actual_view", {"year": "2026"})
        with CaptureQueriesContext(connection) as ctx:
            rows = self.client.get("/expense/annual_view/annual_get_actual/").json()
        self.assertLess(len(ctx), 15)
        groceries = next(r for r in rows if r["category"] == "groceries")
        self.assertEqual((groceries["DEC"], groceries["Total_Actual"]), (10, 120))
