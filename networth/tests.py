from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings

from accounts.models import AccountShare, Accounts, Bank
from budgetapp.scope import FAMILY, PERSONAL, Scope
from expense.test_review import TEST_STORAGES, register
from target.models import categories_table
from trans.models import trans

from . import calc
from .models import Asset, AssetValue, Debt


def tx(user, account, amount, io="expense", category="groceries", when=None):
    c = categories_table.objects.get(user_id=user, categories_name=category)
    return trans.objects.create(user_id=user, description="X", date=when or date.today(), amount=amount,
                                category_id=c, main_category_id=c.main_category_id, IO=io, Accounts_id=account)


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True, SITE_URL="https://example.test")
class NetWorthTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "nora")
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        self.cheq = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                            Starting_balance=1000, Starting_balance_date=date.today() - timedelta(days=60))
        self.card = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Credit", account_name="Visa")

    def add(self, name, kind, tier, value, family=None):
        a = Asset.objects.create(owner=self.user, name=name, kind=kind, tier=tier, family=family)
        AssetValue.objects.create(asset=a, date=date.today() - timedelta(days=10), value=value)
        return a

    def test_totals_tiers_and_quick_access(self):
        tx(self.user, self.cheq, 200, io="income", category="income")
        self.add("House", "house", "hard", 700000)
        self.add("Car", "car", "moderate", 30000)
        self.add("TFSA", "tfsa", "easy", 20000)
        self.add("RRSP", "retirement", "locked", 50000)
        s = calc.summary(Scope(self.user, PERSONAL))
        self.assertEqual(s["total_assets"], 1200 + 700000 + 30000 + 20000 + 50000)
        tiers = {t["key"]: t["value"] for t in s["tiers"]}
        self.assertEqual(tiers, {"liquid": 1200, "easy": 20000, "moderate": 30000, "hard": 700000, "locked": 50000})
        self.assertEqual(s["quick"], 21200)

    def test_card_balance_counts_as_debt(self):
        tx(self.user, self.card, 300)
        tx(self.user, self.card, 100, io="credit card payment", category="credit card payment")
        s = calc.summary(Scope(self.user, PERSONAL))
        card = next(d for d in s["debts"] if d["kind"] == "card")
        self.assertEqual(card["value"], 200)

    def test_debt_goes_down_with_payments_in_its_category(self):
        start = date.today() - timedelta(days=40)
        d = Debt.objects.create(owner=self.user, name="Car loan", kind="car_loan", balance=Decimal("10000"),
                                as_of=start, payment_category="car payment")
        tx(self.user, self.cheq, 400, category="car payment", when=start + timedelta(days=10))
        tx(self.user, self.cheq, 400, category="car payment", when=start + timedelta(days=35))
        tx(self.user, self.cheq, 50, category="groceries", when=start + timedelta(days=12))
        self.assertEqual(calc.debt_balance(d, date.today()), 9200)

    def test_interest_is_added_monthly(self):
        start = date.today() - timedelta(days=40)
        d = Debt.objects.create(owner=self.user, name="Mortgage", kind="mortgage", balance=Decimal("120000"),
                                as_of=start, annual_rate=Decimal("6"))
        self.assertAlmostEqual(calc.debt_balance(d, date.today()), 120600, places=0)

    def test_value_history_uses_latest_value_on_each_day(self):
        a = self.add("Gold", "gold", "easy", 1000)
        AssetValue.objects.create(asset=a, date=date.today(), value=1500)
        self.assertEqual(calc.asset_value(Asset.objects.prefetch_related("values").get(id=a.id), date.today() - timedelta(days=5)), 1000)
        h = calc.history(Scope(self.user, PERSONAL))
        self.assertEqual(len(h), 12)
        self.assertEqual(h[-1]["label"], "Today")

    def test_page_and_forms(self):
        self.assertEqual(self.client.get("/networth/").status_code, 200)
        self.client.post("/networth/asset/add/", {"name": "House", "kind": "house", "value": "720000", "date": date.today().isoformat()})
        house = Asset.objects.get(name="House")
        self.assertEqual(house.tier, "hard")
        self.client.post(f"/networth/asset/{house.id}/", {"value": "730000", "date": date.today().isoformat(), "tier": "hard"})
        self.assertEqual(house.values.count(), 2)
        self.client.post("/networth/debt/add/", {"name": "Mortgage", "kind": "mortgage", "balance": "510000",
                                                 "as_of": date.today().isoformat(), "category": "mortgage"})
        page = self.client.get("/networth/")
        self.assertContains(page, "House")
        self.assertContains(page, "Mortgage")
        self.assertContains(page, "730,000")

    def test_others_cannot_edit_my_items(self):
        a = self.add("Jewellery", "gold", "easy", 5000)
        other = self.client_class()
        register(other, "otto")
        r = other.post(f"/networth/asset/{a.id}/", {"delete": "1"})
        self.assertEqual(r.status_code, 404)
        self.assertTrue(Asset.objects.filter(id=a.id).exists())

    def test_household_items_in_family_view_and_partner_can_edit(self):
        partner_client = self.client_class()
        partner = register(partner_client, "pat")
        sh = AccountShare.objects.create(account=self.cheq, owner=self.user, email="pat@example.com", token="t-nw")
        from accounts import sharing
        sharing.accept(sh, partner)
        from budgetapp.scope import household
        home = household(self.user)
        house = self.add("House", "house", "hard", 700000, family=home)
        self.add("My RRSP", "retirement", "locked", 40000)  # private
        fam = calc.summary(Scope(partner, FAMILY))
        names = [a["name"] for a in fam["assets"]]
        self.assertIn("House", names)
        self.assertNotIn("My RRSP", names)
        self.assertIn("Bank accounts", names)  # the joint chequing account
        partner_client.post(f"/networth/asset/{house.id}/", {"value": "710000", "date": date.today().isoformat()})
        self.assertEqual(house.values.count(), 2)

    def test_accounts_named_tfsa_or_rrsp_count_as_investments(self):
        bank = Bank.objects.get(user_id=self.user, Bank="TD")
        tfsa = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="My TFSA",
                                       Starting_balance=5000, Starting_balance_date=date.today() - timedelta(days=5))
        Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="Work RRSP",
                                Starting_balance=8000, Starting_balance_date=date.today() - timedelta(days=5))
        s = calc.summary(Scope(self.user, PERSONAL))
        tiers = {t["key"]: t["value"] for t in s["tiers"]}
        self.assertEqual(tiers["liquid"], 1000)
        self.assertEqual(tiers["easy"], 5000)
        self.assertEqual(tiers["locked"], 8000)
        names = [a["name"] for a in s["assets"]]
        self.assertIn("My TFSA", names)
        # Override: count the TFSA as plain cash
        self.client.post(f"/networth/account/{tfsa.id}/", {"group": "cash"})
        tiers = {t["key"]: t["value"] for t in calc.summary(Scope(self.user, PERSONAL))["tiers"]}
        self.assertEqual(tiers["liquid"], 6000)
        self.client.post(f"/networth/account/{tfsa.id}/", {"group": ""})  # back to automatic
        tiers = {t["key"]: t["value"] for t in calc.summary(Scope(self.user, PERSONAL))["tiers"]}
        self.assertEqual(tiers["easy"], 5000)
        self.assertContains(self.client.get("/networth/"), "Your accounts")

    def test_mark_all_correct_confirms_every_review_in_one_call(self):
        import json
        txs = [tx(self.user, self.cheq, 10 + i) for i in range(5)]
        trans.objects.filter(id__in=[t.id for t in txs]).update(needs_review=True)
        r = self.client.post("/trans/review/approve/", json.dumps({"ids": [t.id for t in txs]}), content_type="application/json")
        self.assertEqual(r.json()["count"], 5)
        self.assertFalse(trans.objects.filter(user_id=self.user, needs_review=True).exists())
        self.assertContains(self.client.get("/trans/view/"), "Mark all correct")
