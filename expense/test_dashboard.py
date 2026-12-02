"""Dashboard: hide checklist, spending breakdown, trend filter, slice transactions."""
from datetime import date

from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from target.models import categories_table
from trans.models import trans
from userprofile.models import UserProfile

from .test_review import TEST_STORAGES, register


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class DashboardTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "jo")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main")
        self.today = date.today()
        for name, amount in (("housing", 2000), ("groceries", 150), ("groceries", 50), ("gas", 60), ("transfer", 999)):
            c = categories_table.objects.get(user_id=self.user, categories_name=name)
            trans.objects.create(user_id=self.user, description=f"{name} buy", date=self.today.replace(day=1), amount=amount,
                                 category_id=c, main_category_id=c.main_category_id, IO="expense", Accounts_id=self.account)

    def test_close_checklist_is_remembered(self):
        self.assertContains(self.client.get("/expense/dashboard/"), "Getting started")
        self.client.post("/expense/dashboard/hide_setup/")
        self.assertTrue(UserProfile.objects.get(user_id=self.user).hide_setup_checklist)
        self.client.logout()
        self.client.login(username="jo", password="S0me-long-Passw0rd!")
        self.assertNotContains(self.client.get("/expense/dashboard/"), "Getting started")

    def test_breakdown_by_category_and_group(self):
        cats = self.client.get("/expense/dashboard/spent_breakdown/?by=category").json()
        self.assertEqual([(c["label"], c["y"]) for c in cats], [("housing", 2000), ("groceries", 200), ("gas", 60)])
        groups = self.client.get("/expense/dashboard/spent_breakdown/?by=group").json()
        self.assertEqual(groups[0]["label"], "Home")
        self.assertNotIn("transfer", [g["label"] for g in groups])

    def test_trend_still_totals_all_spending(self):
        points = self.client.get("/expense/dashboard/spent_trend/").json()
        self.assertEqual(points[self.today.day - 1]["y"], 2260)

    def test_slice_transactions(self):
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        data = self.client.get(f"/expense/dashboard/slice_transactions/?kind=category&id={g.id}").json()
        self.assertEqual((len(data["rows"]), data["total"]), (2, 200))
        other = self.client_class()
        register(other, "kim")
        self.assertEqual(other.get(f"/expense/dashboard/slice_transactions/?kind=category&id={g.id}").json()["rows"], [])

    def test_monthly_report_uses_selected_month(self):
        old = date(2025, 3, 10)
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        trans.objects.create(user_id=self.user, description="MARCH SHOP", date=old, amount=77, category_id=g,
                             main_category_id=g.main_category_id, IO="expense", Accounts_id=self.account)
        self.client.post("/expense/monthly_view", {"year": "2025", "month": "March"})
        cats = self.client.get("/expense/dashboard/spent_breakdown/?by=category&period=selected").json()
        self.assertEqual([(c["label"], c["y"]) for c in cats], [("groceries", 77)])
        data = self.client.get(f"/expense/dashboard/slice_transactions/?kind=category&id={g.id}&period=selected").json()
        self.assertEqual((data["month"], data["rows"][0]["description"]), ("March 2025", "MARCH SHOP"))
        # dashboard (no period) still shows this month
        self.assertEqual(self.client.get("/expense/dashboard/spent_breakdown/?by=category").json()[0]["label"], "housing")

    def test_daily_spent_total_and_one_category(self):
        g = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        total = self.client.get("/expense/monthly_view/category_spent_daily/").json()
        one = self.client.get(f"/expense/monthly_view/category_spent_daily/?kind=category&id={g.id}").json()
        self.assertEqual(total[0]["y"], 3259)  # all expense rows, as before (includes the transfer row)
        self.assertEqual(one[0]["y"], 200)
        self.assertEqual(len(one), len(total))

    def test_goal_page_empty_state_and_remembers_goal(self):
        r = self.client.get("/expense/saving_goal/")
        self.assertContains(r, "Set a saving goal")
        self.assertContains(r, "/saving/goal")
        from saving.models import SavingGoal
        g1 = SavingGoal.objects.create(user_id=self.user, Goal_name="Trip", Goal=1000, Account=self.account,
                                       create_date=date(2026, 1, 1), due_date=date(2027, 1, 1))
        g2 = SavingGoal.objects.create(user_id=self.user, Goal_name="Car", Goal=5000, Account=self.account,
                                       create_date=date(2026, 1, 1), due_date=date(2028, 1, 1))
        r = self.client.get("/expense/saving_goal/")
        self.assertNotContains(r, "Set a saving goal")
        self.assertEqual(r.context["selected_goal"], g1)
        self.client.post("/expense/saving_goal/", {"Saving_goal": g2.id})
        self.assertEqual(self.client.get("/expense/saving_goal/").context["selected_goal"], g2)


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class NewLookTests(TestCase):
    """Phase 1 update 2: search, install support, menu, empty states."""

    def setUp(self):
        self.user = register(self.client, "ana")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.account = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main")
        c = categories_table.objects.get(user_id=self.user, categories_name="groceries")
        trans.objects.create(user_id=self.user, description="SUPERSTORE 123", date=date.today(), amount=42,
                             category_id=c, main_category_id=c.main_category_id, IO="expense", Accounts_id=self.account)

    def test_search_finds_own_transactions_only(self):
        rows = self.client.get("/trans/search/?q=superstore").json()
        self.assertEqual([r["description"] for r in rows], ["SUPERSTORE 123"])
        self.assertEqual(self.client.get("/trans/search/?q=s").json(), [])  # too short
        other = self.client_class()
        register(other, "bo")
        self.assertEqual(other.get("/trans/search/?q=superstore").json(), [])

    def test_search_needs_login(self):
        self.client.logout()
        self.assertEqual(self.client.get("/trans/search/?q=superstore").status_code, 302)

    def test_install_files(self):
        manifest = self.client.get("/manifest.webmanifest")
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        self.assertEqual(manifest.json()["display"], "standalone")
        worker = self.client.get("/sw.js")
        self.assertEqual(worker["Content-Type"], "application/javascript")
        self.assertIn("caches", worker.content.decode())

    def test_layout_has_new_menu(self):
        page = self.client.get("/expense/dashboard/")
        self.assertContains(page, 'class="mn-topbar"')
        self.assertContains(page, 'class="mn-tabbar"')
        self.assertContains(page, ">AT<")  # initials in the account button
        self.assertContains(page, 'data-empty-template="mnLastMonth"')

    def test_signed_out_pages_render(self):
        self.client.logout()
        for path in ("/", "/register/", "/about/", "/reset_password/"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
