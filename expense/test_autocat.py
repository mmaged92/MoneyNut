"""Tests for automatic categorisation and the review flow."""
import json
from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from target.models import categories_table
from trans.autocat import Categorizer, find_recurring, merchant_key, suggest_keyword
from trans.models import FileMapping, categorization, trans

from .test_review import TEST_STORAGES, register


class AutocatUnitTests(TestCase):
    def test_merchant_key_ignores_store_numbers_and_noise(self):
        self.assertEqual(merchant_key("TIM HORTONS #1234 CALGARY AB"), "tim hortons")
        self.assertEqual(merchant_key("POS PURCHASE NETFLIX.COM 866-579-7172"), "netflix")
        self.assertEqual(suggest_keyword("NETFLIX.COM 866-579-7172"), "netflix")
        self.assertEqual(merchant_key("PAYPAL *OPENAI *CHATGPT"), "paypal openai")
        self.assertEqual(merchant_key("Auto withdrawal by SCOTIA AUTO LOAN"), "scotia")

    def test_never_guesses_personal_transfers(self):
        rows = [(f"Interac e-Transfer sent to Abi {i}", 50, 3, date(2026, 1, i + 1)) for i in range(15)]
        model = Categorizer().fit(rows)
        self.assertIsNone(model.predict("Interac e-Transfer sent to Abi", 50)[0])

    def test_learns_merchants_and_refuses_unknown(self):
        rows = []
        d = date(2026, 1, 1)
        for i in range(12):
            rows.append((f"SAFEWAY #{100 + i} CALGARY", 80 + i, 1, d + timedelta(days=i)))
            rows.append((f"SHELL C{200 + i} CALGARY", 50, 2, d + timedelta(days=i)))
        model = Categorizer().fit(rows)
        cat, conf, reason = model.predict("SAFEWAY #999 EDMONTON", 95)
        self.assertEqual(cat, 1)
        self.assertGreaterEqual(conf, 0.55)
        self.assertEqual(model.predict("TOTALLY NEW SHOP", 40)[0], None)

    def test_recurring_monthly_charge(self):
        rows = [("NETFLIX.COM 866", date(2026, m, 3), 16.49, 7) for m in range(1, 7)]
        found = find_recurring(rows)
        self.assertEqual(found["netflix"]["frequency"], "monthly")
        self.assertEqual(found["netflix"]["next_date"], date(2026, 7, 3))


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class AutocatFlowTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "dana")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing",
                                               account_name="Main", Starting_balance=0,
                                               Starting_balance_date=date(2026, 1, 1))
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date",
                                   Amount_header_name="Amount", Description_header_name="Description")
        self.cat = lambda n: categories_table.objects.get(user_id=self.user, categories_name=n)
        # history the person categorised themselves
        for i in range(8):
            for desc, cat, amt in (("SAFEWAY #{} CALGARY", "groceries", 90), ("SHELL C{} CALGARY", "gas", 55),
                                   ("SHOPPERS DRUG MART #{}", "health", 30)):
                c = self.cat(cat)
                trans.objects.create(user_id=self.user, description=desc.format(100 + i),
                                     date=date(2026, 1, 1) + timedelta(days=i * 3), amount=amt,
                                     category_id=c, main_category_id=c.main_category_id, IO="expense",
                                     Accounts_id=self.account)

    def upload(self, body):
        return self.client.post("/trans/", {
            "input_type": "file_upload", "card_type": "Debit", "account_name": "Main",
            "file_path": SimpleUploadedFile("b.csv", body, content_type="text/csv")})

    def test_import_categorises_known_merchants_and_flags_them(self):
        r = self.upload(b"Date,Description,Amount\n"
                        b"11/01/2026,SAFEWAY #777 CALGARY,-64.10\n"
                        b"11/02/2026,SOMEWHERE NEVER SEEN,-12.00\n")
        self.assertIn("auto=1", r.url)
        safeway = trans.objects.get(description="SAFEWAY #777 CALGARY")
        self.assertEqual(safeway.category_id, self.cat("groceries"))
        self.assertTrue(safeway.needs_review)
        self.assertEqual(safeway.category_source, "auto")
        self.assertGreater(safeway.auto_confidence, 0.5)
        self.assertTrue(safeway.auto_reason)
        unknown = trans.objects.get(description="SOMEWHERE NEVER SEEN")
        self.assertEqual(unknown.category_id, self.cat("unassigned"))
        self.assertFalse(unknown.needs_review)

    def test_keyword_rules_still_win_and_are_not_flagged(self):
        categorization.objects.create(user_id=self.user, keyword="safeway", category_id=self.cat("food delivery"))
        self.upload(b"Date,Description,Amount\n11/01/2026,SAFEWAY #777 CALGARY,-64.10\n")
        t = trans.objects.get(description="SAFEWAY #777 CALGARY")
        self.assertEqual(t.category_id, self.cat("food delivery"))
        self.assertFalse(t.needs_review)
        self.assertEqual(t.category_source, "keyword")

    def test_reupload_after_recategorising_is_still_skipped(self):
        body = b"Date,Description,Amount\n11/01/2026,SAFEWAY #777 CALGARY,-64.10\n"
        self.upload(body)
        t = trans.objects.get(description="SAFEWAY #777 CALGARY")
        t.category_id = self.cat("gifts")
        t.save()
        self.upload(body)
        self.assertEqual(trans.objects.filter(description="SAFEWAY #777 CALGARY").count(), 1)

    def test_approve_clears_flag_and_becomes_training_data(self):
        self.upload(b"Date,Description,Amount\n11/01/2026,SAFEWAY #777 CALGARY,-64.10\n")
        t = trans.objects.get(description="SAFEWAY #777 CALGARY")
        self.client.post("/trans/review/approve/", json.dumps({"ids": [t.id]}), content_type="application/json")
        t.refresh_from_db()
        self.assertFalse(t.needs_review)
        self.assertEqual(t.category_source, "confirmed")

    def test_correction_clears_flag_and_offers_keyword(self):
        self.upload(b"Date,Description,Amount\n11/01/2026,SAFEWAY #777 CALGARY,-64.10\n")
        t = trans.objects.get(description="SAFEWAY #777 CALGARY")
        r = self.client.put("/trans/category_update/", json.dumps(
            {"transaction_id": t.id, "new_value": "gifts"}), content_type="application/json").json()
        t.refresh_from_db()
        self.assertFalse(t.needs_review)
        self.assertEqual(t.category_source, "manual")
        self.assertEqual(r["suggestion"]["keyword"], "safeway")
        self.assertEqual(r["suggestion"]["similar_count"], 8)

    def test_remember_creates_rule_and_updates_similar(self):
        t = trans.objects.filter(description__startswith="SAFEWAY").first()
        r = self.client.post("/trans/remember/", json.dumps(
            {"keyword": "safeway", "category": "gifts", "apply_similar": True}), content_type="application/json").json()
        self.assertEqual(r["applied"], 8)
        self.assertTrue(categorization.objects.filter(user_id=self.user, keyword="safeway").exists())
        t.refresh_from_db()
        self.assertEqual(t.category_id, self.cat("gifts"))

    def test_autocategorize_button_and_status(self):
        u = self.cat("unassigned")
        trans.objects.create(user_id=self.user, description="SHELL C999 EDMONTON", date=date(2026, 11, 1),
                             amount=60, category_id=u, main_category_id=u.main_category_id, IO="expense",
                             Accounts_id=self.account)
        r = self.client.post("/trans/autocategorize/").json()
        self.assertEqual(r["count"], 1)
        status = self.client.get("/trans/autocat_status/").json()
        self.assertEqual(status["needs_review"], 1)
        self.assertEqual(status["learned_from"], 24)

    def test_rerun_rechecks_unreviewed_guesses(self):
        u = self.cat("unassigned")
        stale = trans.objects.create(user_id=self.user, description="Interac e-Transfer sent to Abi", date=date(2026, 11, 1),
                                     amount=60, category_id=self.cat("gifts"), IO="expense", Accounts_id=self.account,
                                     category_source="auto", needs_review=True, auto_confidence=0.6)
        self.client.post("/trans/autocategorize/")
        stale.refresh_from_db()
        self.assertEqual(stale.category_id, u)
        self.assertFalse(stale.needs_review)

    def test_bulk_category_and_other_users_rows_untouched(self):
        other = register(self.client_class(), "erin")
        ob = Bank.objects.create(Bank="X", user_id=other)
        oa = Accounts.objects.create(user_id=other, Bank=ob, account_name="O")
        oc = categories_table.objects.get(user_id=other, categories_name="gas")
        theirs = trans.objects.create(user_id=other, description="x", date=date(2026, 1, 1), amount=1,
                                      category_id=oc, IO="expense", Accounts_id=oa)
        mine = list(trans.objects.filter(user_id=self.user).values_list("id", flat=True)[:3])
        r = self.client.post("/trans/bulk_category/", json.dumps({"ids": mine + [theirs.id], "category": "gifts"}),
                             content_type="application/json").json()
        self.assertEqual(r["count"], 3)
        theirs.refresh_from_db()
        self.assertEqual(theirs.category_id, oc)

    def test_list_endpoint_includes_review_fields_newest_first(self):
        rows = self.client.get("/trans/all/").json()
        self.assertEqual(len(rows), 24)
        self.assertGreaterEqual(rows[0]["Date"], rows[-1]["Date"])
        self.assertIn("needs_review", rows[0])

    def test_dashboard_shows_review_banner(self):
        trans.objects.filter(user_id=self.user).update(needs_review=True)
        r = self.client.get("/expense/dashboard/")
        self.assertContains(r, "auto-categorised to review")
        self.assertContains(r, "?review=1")
