"""Home page: what is left to spend, the budget bars and the acorn stash."""
from datetime import date

from django.test import RequestFactory, TestCase, override_settings

from accounts.models import Accounts, Bank
from expense import home
from budgetapp.scope import report_scope
from target.models import budget_target, categories_table
from trans.models import trans

from .test_review import TEST_STORAGES, register

TODAY = date(2026, 6, 21)


def parts(banks=0, tfsa=0, rrsp=0, has_tfsa=True, has_rrsp=True):
    return {"banks": banks, "tfsa": tfsa, "rrsp": rrsp, "total": banks + tfsa + rrsp,
            "has_tfsa": has_tfsa, "has_rrsp": has_rrsp}


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class HomeTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "hana")
        bank = Bank.objects.create(user_id=self.user, Bank="Test Bank")
        self.account = Accounts.objects.create(user_id=self.user, account_type="Chequing", Bank=bank,
                                               account_name="Main", Starting_balance=0)

    def category(self, name):
        return categories_table.objects.filter(user_id=self.user, categories_name=name).first()

    def spend(self, name, amount, when=TODAY):
        trans.objects.create(user_id=self.user, description=name, amount=amount, date=when, IO="expense",
                             category_id=self.category(name), Accounts_id=self.account)

    def budget(self, name, amount):
        budget_target.objects.create(user_id=self.user, category_id=self.category(name), target=amount,
                                     date=TODAY.replace(day=1))

    def numbers(self):
        request = RequestFactory().get("/")
        request.user, request.session = self.user, {}
        return home.month_budget(report_scope(request), TODAY)

    def test_left_and_per_day(self):
        self.budget("groceries", 600)
        self.spend("groceries", 100)
        self.spend("groceries", 999, date(2026, 5, 31))  # last month does not count
        n = self.numbers()
        self.assertEqual((n["spent"], n["left"], n["days"], n["per_day"]), (100, 500, 10, 50))

    def test_over_budget_comes_first(self):
        self.budget("groceries", 600)
        self.budget("gas", 50)
        self.spend("gas", 80)
        rows = self.numbers()["rows"]
        self.assertEqual([r["name"] for r in rows], ["gas", "groceries"])
        self.assertEqual((rows[0]["state"], rows[0]["over"], rows[0]["pct"]), ("over", 30, 100))

    def test_acorns_fit_and_share_one_size(self):
        s = home.stash(parts(banks=24773, tfsa=10480, has_rrsp=False))
        self.assertEqual(s["acorn"], 1000)
        self.assertEqual([len(b["acorns"]) for b in s["burrows"]], [24, 10])

    def test_stash_handles_zero_negative_and_huge(self):
        self.assertEqual(len(home.stash(parts())["burrows"][0]["acorns"]), 0)
        self.assertEqual(len(home.stash(parts(banks=-500))["burrows"][0]["acorns"]), 0)
        self.assertLessEqual(len(home.stash(parts(banks=9e9))["burrows"][0]["acorns"]), home.MAX_ACORNS)

    def test_page_opens_for_a_new_user(self):
        page = self.client.get("/expense/dashboard/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "data-month=")

    def test_page_when_over_budget(self):
        self.budget("gas", 50)
        today = date.today()
        budget_target.objects.create(user_id=self.user, category_id=self.category("gas"), target=50,
                                     date=today.replace(day=1))
        self.spend("gas", 80, today)
        self.assertContains(self.client.get("/expense/dashboard/"), "over budget in")
        self.assertContains(self.client.get("/expense/dashboard/"), "spent so far")
