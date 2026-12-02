"""Tests that reproduce the bugs found in the code review.

Each test asserts the CORRECT behaviour, so a failing test means the bug is real.
Run with:  DJANGO_SECRET_KEY=test python manage.py test expense.test_review -v 2
"""
import json
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from family.models import family, familyMemebers
from saving.models import SavingGoal, SavingTarget
from target.models import budget_target, categories_table
from trans.models import FileMapping, categorization, trans

TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def register(client, username):
    """Sign up through the real /register/ view so default categories get created."""
    client.post("/register/", {
        "first_name": username, "last_name": "Test", "username": username,
        "email": f"{username}@example.com",
        "password1": "S0me-long-Passw0rd!", "password2": "S0me-long-Passw0rd!",
    })
    return User.objects.get(username=username)


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class ReviewBugTests(TestCase):
    def setUp(self):
        self.client_a = self.client_class(raise_request_exception=False)
        self.client_b = self.client_class(raise_request_exception=False)
        self.alice = register(self.client_a, "alice")
        self.bob = register(self.client_b, "bob")

        self.bank = Bank.objects.create(Bank="TD", user_id=self.alice)
        self.account = Accounts.objects.create(
            user_id=self.alice, Bank=self.bank, account_type="Chequing",
            account_name="Alice Chequing", Starting_balance=1000,
            Starting_balance_date=date.today() - timedelta(days=5),
        )
        self.groceries = categories_table.objects.get(user_id=self.alice, categories_name="groceries")
        self.tx = trans.objects.create(
            user_id=self.alice, description="STARBUCKS COFFEE #12", date=date.today(),
            amount=5.25, category_id=self.groceries,
            main_category_id=self.groceries.main_category_id,
            IO="expense", Accounts_id=self.account,
        )

    # ---------- 1. Other users can edit / delete your data ----------
    def test_other_user_cannot_delete_my_transaction(self):
        self.client_b.delete("/trans/delete/", json.dumps({"transaction_id": self.tx.id}),
                             content_type="application/json")
        self.assertTrue(trans.objects.filter(id=self.tx.id).exists(),
                        "Bob deleted Alice's transaction")

    def test_other_user_cannot_change_my_amount(self):
        self.client_b.put("/trans/amount_update/",
                          json.dumps({"transaction_id": self.tx.id, "new_value": 99999}),
                          content_type="application/json")
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.amount, 5.25, "Bob changed Alice's transaction amount")

    def test_other_user_cannot_delete_my_budget_target(self):
        target = budget_target.objects.create(user_id=self.alice, frequency="monthly",
                                              category_id=self.groceries, target=500,
                                              date=date.today())
        self.client_b.delete("/target/targetinsert/delete", json.dumps({"target_id": target.id}),
                             content_type="application/json")
        self.assertTrue(budget_target.objects.filter(id=target.id).exists(),
                        "Bob deleted Alice's budget target")

    def test_other_user_cannot_change_my_file_mapping(self):
        self.client_b.post("/trans/file_mapping/", json.dumps({
            "Date_column_name": "x", "Description_column_name": "y",
            "Amount_column_name": "z", "account_name_mapping": self.account.id}),
            content_type="application/json")
        self.assertFalse(FileMapping.objects.filter(account_id=self.account).exists(),
                         "Bob set the CSV mapping on Alice's account")


    # ---------- 3. Month selection is shared between users ----------
    def test_month_selection_is_not_shared_between_users(self):
        budget_target.objects.create(user_id=self.alice, frequency="monthly",
                                     category_id=self.groceries, target=500, date=date.today())
        before = self.client_a.get("/expense/monthly_view/monthly_get/").json()
        # Bob looks at an old month; Alice changes nothing.
        self.client_b.post("/expense/monthly_view", {"year": "2023", "month": "January"})
        after = self.client_a.get("/expense/monthly_view/monthly_get/").json()
        self.assertEqual(before, after, "Bob picking January 2023 changed Alice's monthly view")

    # ---------- 4. Saving goal maths ----------
    def test_empty_account_is_not_goal_complete(self):
        self.account.Starting_balance = 0
        self.account.save()
        trans.objects.filter(user_id=self.alice).delete()
        self.client_a.get("/expense/dashboard/current_balance/")  # recalculates Balance
        goal = SavingGoal.objects.create(user_id=self.alice, Goal_name="Trip", Goal=1000,
                                         Account=self.account, create_date=date.today() - timedelta(days=30),
                                         due_date=date.today() + timedelta(days=300))
        r = self.client_a.post("/expense/saving_goal/", {"Saving_goal": goal.id})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("Goal Complete", r.content.decode(),
                         "$0 saved toward a $1,000 goal shows 'Goal Complete'")

    def test_goal_page_works_on_due_date(self):
        goal = SavingGoal.objects.create(user_id=self.alice, Goal_name="Trip", Goal=5000,
                                         Account=self.account, create_date=date.today() - timedelta(days=30),
                                         due_date=date.today())
        self.client_a.get("/expense/dashboard/current_balance/")
        r = self.client_a.post("/expense/saving_goal/", {"Saving_goal": goal.id})
        self.assertEqual(r.status_code, 200, "Saving goal page crashes on its due date")

    # ---------- 5. Deleting a keyword wipes categories ----------
    def test_deleting_unrelated_keyword_keeps_categories(self):
        categorization.objects.create(user_id=self.alice, keyword="coffee", category_id=self.groceries)
        gas_cat = categories_table.objects.get(user_id=self.alice, categories_name="gas")
        gas_kw = categorization.objects.create(user_id=self.alice, keyword="shell", category_id=gas_cat)
        self.client_a.delete("/trans/keyword/delete", json.dumps({"keyword_id": gas_kw.id}),
                             content_type="application/json")
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.category_id, self.groceries,
                         "Deleting the 'shell' keyword removed the category from a coffee purchase")

    # ---------- 6. Dashboard crash ----------
    def test_dashboard_balance_with_account_missing_start_date(self):
        Accounts.objects.create(user_id=self.alice, Bank=self.bank, account_type="Saving",
                                account_name="New savings", Starting_balance=0)
        r = self.client_a.get("/expense/dashboard/current_balance/")
        self.assertEqual(r.status_code, 200, "Dashboard balance crashes when an account has no start date")

    # ---------- 7. CSV import ----------
    def test_csv_with_blank_amount_imports_cleanly(self):
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date",
                                   Amount_header_name="Amount", Description_header_name="Description")
        csv_bytes = (b"Date,Description,Amount\n"
                     b"11/01/2026,GROCERY STORE,-40.00\n"
                     b"11/02/2026,PENDING HOLD,\n"
                     b"11/03/2026,PHARMACY,-12.00\n")
        r = self.client_a.post("/trans/", {
            "input_type": "file_upload", "card_type": "Debit", "account_name": "Alice Chequing",
            "file_path": SimpleUploadedFile("bank.csv", csv_bytes, content_type="text/csv")})
        self.assertIn("file_upload_success", r.url, "CSV with a blank amount fails to import")

    def test_csv_iso_dates_import(self):
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date",
                                   Amount_header_name="Amount", Description_header_name="Description")
        csv_bytes = b"Date,Description,Amount\n2026-11-01,GROCERY STORE,-40.00\n"
        r = self.client_a.post("/trans/", {
            "input_type": "file_upload", "card_type": "Debit", "account_name": "Alice Chequing",
            "file_path": SimpleUploadedFile("bank.csv", csv_bytes, content_type="text/csv")})
        self.assertIn("file_upload_success", r.url)

    def test_same_csv_uploaded_twice_is_not_duplicated(self):
        """Intended behaviour: re-uploading the same data must not create duplicates."""
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date",
                                   Amount_header_name="Amount", Description_header_name="Description")
        csv_bytes = (b"Date,Description,Amount\n"
                     b"11/05/2026,TIM HORTONS,-2.50\n"
                     b"11/06/2026,COSTCO,-120.00\n")
        for _ in range(2):
            self.client_a.post("/trans/", {
                "input_type": "file_upload", "card_type": "Debit", "account_name": "Alice Chequing",
                "file_path": SimpleUploadedFile("bank.csv", csv_bytes, content_type="text/csv")})
        self.assertEqual(trans.objects.filter(user_id=self.alice, description="TIM HORTONS").count(), 1)
        self.assertEqual(trans.objects.filter(user_id=self.alice, description="COSTCO").count(), 1)

    def test_bad_csv_row_saves_nothing(self):
        FileMapping.objects.create(account_id=self.account, Date_header_name="Date",
                                   Amount_header_name="Amount", Description_header_name="Description")
        csv_bytes = (b"Date,Description,Amount\n"
                     b"11/01/2026,GOOD ROW,-40.00\n"
                     b"not a date,BAD ROW,-12.00\n")
        r = self.client_a.post("/trans/", {
            "input_type": "file_upload", "card_type": "Debit", "account_name": "Alice Chequing",
            "file_path": SimpleUploadedFile("bank.csv", csv_bytes, content_type="text/csv")})
        self.assertIn("file_upload_fail", r.url)
        self.assertFalse(trans.objects.filter(description="GOOD ROW").exists(),
                         "A failed import left half the file saved")

    # ---------- 8. Category / type mismatches ----------
    def test_semi_monthly_frequency_is_kept(self):
        st = SavingTarget.objects.create(user_id=self.alice, frequency="monthly",
                                         Saving_target=100, date=date.today())
        self.client_a.put("/saving/freq_update", json.dumps(
            {"newValue": "semi-monthly", "saving_target_id": st.id}), content_type="application/json")
        st.refresh_from_db()
        self.assertEqual(st.frequency, "semi-monthly", "semi-monthly was saved as bi-weekly")

    def test_cashback_category_is_not_expense(self):
        self.client_a.put("/trans/category_update/", json.dumps(
            {"transaction_id": self.tx.id, "new_value": "refund or cashback"}),
            content_type="application/json")
        self.tx.refresh_from_db()
        self.assertNotEqual(self.tx.IO, "expense", "A cashback was recorded as an expense")

    # ---------- 9. Old family links ----------
    def test_old_family_links_go_to_joint_accounts(self):
        for url in ("/family/", "/family/add_family", "/family/dashboard_family/"):
            r = self.client_b.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/accounts/", r.url)


    # ---------- 10. Smaller crashes ----------
    def test_logout_link_works(self):
        r = self.client_a.get("/logout/")
        self.assertLess(r.status_code, 500, "GET /logout/ crashes")

    def test_logged_out_user_redirects_to_real_login_page(self):
        r = self.client_class().get("/trans/")
        self.assertEqual(r.status_code, 302)
        target = self.client_class().get(r.url)
        self.assertNotEqual(target.status_code, 404, f"Login redirect goes to {r.url}, which is a 404")


    def test_annual_view_includes_late_december(self):
        trans.objects.create(user_id=self.alice, description="XMAS", date=date(2025, 12, 20), amount=100,
                             category_id=self.groceries, main_category_id=self.groceries.main_category_id,
                             IO="expense", Accounts_id=self.account)
        self.client_a.post("/expense/annual_view/annual_actual_view", {"year": "2025"})
        rows = self.client_a.get("/expense/annual_view/annual_get_actual/").json()
        groceries = next(r for r in rows if r["category"] == "groceries")
        self.assertEqual(groceries["Total_Actual"], 100, "Dec 2-31 spending missing from the annual total")

    # ---------- Smoke test: every main page loads for a normal user ----------
    def test_main_pages_load(self):
        pages = ["/expense/dashboard/", "/trans/", "/trans/view/", "/trans/keyword/",
                 "/target/", "/target/targetinsert/", "/accounts/", "/accounts/add_bank/",
                 "/saving/", "/saving/income", "/saving/goal", "/expense/monthly_view",
                 "/expense/annual_view/annual_target_view", "/expense/annual_view/annual_actual_view",
                 "/expense/saving_goal/", "/profile/",
                 "/expense/dashboard/total_spent/", "/expense/dashboard/current_balance/",
                 "/expense/dashboard/fixed_fees_remaining/", "/expense/dashboard/this_month_status/",
                 "/expense/dashboard/spent_trend/", "/expense/dashboard/this_month_trans/",
                 "/expense/monthly_view/monthly_get/", "/expense/annual_view/annual_get_actual/",
                 "/expense/annual_view/annual_get_target/", "/trans/all/"]
        broken = []
        for p in pages:
            r = self.client_a.get(p)
            if r.status_code >= 400:
                broken.append(f"{p} -> {r.status_code}")
        self.assertEqual(broken, [], "Pages that fail for a normal user")


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=False)
class InviteOnlySignupTests(TestCase):
    def test_stranger_cannot_sign_up(self):
        r = self.client.post("/register/", {
            "first_name": "Eve", "last_name": "X", "username": "eve", "email": "eve@example.com",
            "password1": "S0me-long-Passw0rd!", "password2": "S0me-long-Passw0rd!"})
        self.assertIn("invite_only", r.url)
        self.assertFalse(User.objects.filter(username="eve").exists())

    def test_invited_person_can_sign_up(self):
        from family.models import invitationstatus
        inviter = User.objects.create_user("host", "host@example.com", "x")
        invitationstatus.objects.create(user_id=inviter, email_sent="Sam@Example.com",
                                        invitation_status="invitation sent")
        self.client.post("/register/", {
            "first_name": "Sam", "last_name": "X", "username": "sam", "email": "sam@example.com",
            "password1": "S0me-long-Passw0rd!", "password2": "S0me-long-Passw0rd!"})
        self.assertTrue(User.objects.filter(username="sam").exists())


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class MoneyPrecisionTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "carol")
        bank = Bank.objects.create(Bank="RBC", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing",
                                               account_name="Main", Starting_balance="0.10",
                                               Starting_balance_date=date.today())
        cat = categories_table.objects.get(user_id=self.user, categories_name="income")
        trans.objects.create(user_id=self.user, description="pay", date=date.today(), amount="0.20",
                             category_id=cat, main_category_id=cat.main_category_id,
                             IO="income", Accounts_id=self.account)

    def test_balance_is_exact_and_sent_as_number(self):
        r = self.client.get("/expense/dashboard/current_balance/")
        self.assertEqual(r.json(), "0.30$")
        rows = self.client.get("/accounts/getaccounts/").json()
        self.assertEqual(rows[0]["account_balance"], 0.3)  # a JSON number, not "0.30"

    def test_fixed_fee_toggle_is_boolean(self):
        cat = categories_table.objects.get(user_id=self.user, categories_name="housing")
        self.client.put("/target/fixed_fees_update/", json.dumps({"new_value": True, "category_id": cat.id}),
                        content_type="application/json")
        cat.refresh_from_db()
        self.assertIs(cat.Fixed_fees, True)
        self.assertEqual(categories_table.objects.filter(user_id=self.user, Fixed_fees=True).count(), 1)
