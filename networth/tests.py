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

    def test_reports_leave_out_retirement_accounts(self):
        from accounts.views import update_account_balance
        from budgetapp.scope import for_reports
        bank = Bank.objects.get(user_id=self.user, Bank="TD")
        tfsa = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="My TFSA",
                                       Starting_balance=5000, Starting_balance_date=date.today() - timedelta(days=5))
        rrsp = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="Work RRSP",
                                       Starting_balance=8000, Starting_balance_date=date.today() - timedelta(days=5))
        tx(self.user, self.cheq, 50)
        tx(self.user, tfsa, 20)
        tx(self.user, rrsp, 300)
        scope = for_reports(Scope(self.user, PERSONAL))
        self.assertEqual(sorted(scope.transactions().values_list("amount", flat=True)), [20, 50])
        self.assertNotIn(rrsp, scope.accounts())
        self.assertEqual(round(update_account_balance(scope)), 950 + 4980)
        # The Transactions page still shows every account
        self.assertEqual(Scope(self.user, PERSONAL).transactions().count(), 3)
        # Monthly report: spending leaves the RRSP out
        res = self.client.get("/expense/dashboard/")
        self.assertEqual(res.status_code, 200)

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


from unittest import mock


def fake_json(url):
    if "er-api" in url:
        return {"result": "success", "rates": {"EGP": 40.0, "USD": 0.70, "EUR": 0.65}}
    return {"price": 3500.0}  # USD per troy ounce


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class PricesTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "gina")

    @mock.patch("networth.prices._get_json", side_effect=fake_json)
    def test_update_stores_rates_and_gold(self, _):
        from networth import prices
        from networth.models import Price
        self.assertTrue(prices.update().startswith("updated"))
        self.assertAlmostEqual(float(Price.objects.get(code="EGP").cad), 0.025)
        per_gram_cad = 3500 / 0.70 / 31.1034768
        self.assertAlmostEqual(float(Price.objects.get(code="GOLD_G").cad), per_gram_cad, places=4)
        self.assertEqual(prices.update(), "prices already up to date")

    @mock.patch("networth.prices._get_json", side_effect=OSError("offline"))
    def test_offline_keeps_old_prices(self, _):
        from networth import prices
        self.assertEqual(prices.update(force=True), "could not reach the price services")

    @mock.patch("networth.prices._get_json", side_effect=fake_json)
    def test_egp_flat_and_21k_gold_in_cad(self, _):
        from networth import prices
        prices.update()
        flat = Asset.objects.create(owner=self.user, name="Egypt flat", kind="property", tier="hard", currency="EGP")
        AssetValue.objects.create(asset=flat, date=date.today(), value=4000000)
        gold = Asset.objects.create(owner=self.user, name="Gold", kind="gold", tier="easy", unit="grams", karat=21)
        AssetValue.objects.create(asset=gold, date=date.today(), value=100)
        rrsp = Asset.objects.create(owner=self.user, name="RRSP", kind="retirement", tier="locked")
        AssetValue.objects.create(asset=rrsp, date=date.today(), value=50000)
        s = calc.summary(Scope(self.user, PERSONAL))
        values = {a["name"]: a["value"] for a in s["assets"]}
        self.assertAlmostEqual(values["Egypt flat"], 100000, places=0)
        self.assertAlmostEqual(values["Gold"], 100 * (3500 / 0.70 / 31.1034768) * 21 / 24, places=0)
        self.assertEqual(s["retirement"], 50000)
        page = self.client.get("/networth/")
        self.assertContains(page, "4,000,000 EGP")
        self.assertContains(page, "100.0 g of 21k gold")
        self.assertContains(page, "Saved for retirement")

    def test_forms_take_currency_and_grams(self):
        self.client.post("/networth/asset/add/", {"name": "Flat", "kind": "property", "unit": "money",
                                                  "currency": "EGP", "value": "3000000"})
        self.client.post("/networth/asset/add/", {"name": "Bracelet", "kind": "gold", "unit": "grams",
                                                  "karat": "18", "value": "25"})
        self.assertEqual(Asset.objects.get(name="Flat").currency, "EGP")
        b = Asset.objects.get(name="Bracelet")
        self.assertEqual((b.unit, b.karat), ("grams", 18))

    def test_nightly_schedule(self):
        from datetime import datetime
        from django.utils import timezone
        from networth import prices
        from networth.models import Price
        self.assertTrue(prices.due())  # nothing stored yet
        today = timezone.localdate()
        Price.objects.create(date=today - timedelta(days=1), code="GOLD_G", cad=100)
        noon = timezone.make_aware(datetime(today.year, today.month, today.day, 12))
        night = timezone.make_aware(datetime(today.year, today.month, today.day, 22))
        self.assertFalse(prices.due(noon))
        self.assertTrue(prices.due(night))


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class LoanTermsTests(TestCase):
    """A mortgage entered with its terms follows the bank's payment schedule."""
    def setUp(self):
        self.user = register(self.client, "mona")

    def mortgage(self, **kw):
        fields = dict(owner=self.user, name="Mortgage", kind="mortgage", balance=Decimal("400000.00"),
                      as_of=date(2026, 12, 5), annual_rate=Decimal("4.5"), payment=Decimal("2500.00"),
                      frequency="monthly", rate_type="variable")
        fields.update(kw)
        return Debt.objects.create(**fields)

    def test_balance_follows_the_payment_schedule(self):
        d = self.mortgage()
        # Before the next payment the bank shows the balance after the last one.
        self.assertEqual(calc.debt_balance(d, date(2026, 12, 20)), 400000.0)
        # Jan 5: 31 days of interest (400,000 x 4.5% x 31/365 = 1,528.77), then the payment.
        self.assertAlmostEqual(calc.debt_balance(d, date(2027, 1, 5)), 399028.77, places=2)

    def test_next_payment_and_payoff_match_the_bank(self):
        info = calc.loan_info(self.mortgage(), date(2026, 12, 10))
        self.assertEqual(info["next_date"], date(2027, 1, 5))
        self.assertAlmostEqual(info["next_interest"] + info["next_principal"], 2500.00, places=2)
        months = (info["payoff"].year - 2026) * 12 + info["payoff"].month - 12
        self.assertTrue(240 <= months <= 300, months)

    def test_fixed_rate_uses_semi_annual_compounding(self):
        d = self.mortgage(rate_type="fixed", annual_rate=Decimal("5"), balance=Decimal("100000"), payment=Decimal("1000"))
        expected = 100000 * ((1 + 0.05 / 2) ** (2 / 12) - 1)
        self.assertAlmostEqual(calc.loan_schedule(d, date(2027, 1, 5))[0][1], round(expected, 2), places=2)

    def test_add_and_edit_loan_terms_in_the_app(self):
        self.client.post("/networth/debt/add/", {
            "name": "Mortgage", "kind": "mortgage", "method": "terms", "balance": "400,000.00",
            "as_of": "2026-12-05", "rate": "4.5", "rate_type": "variable", "payment": "2,500.00",
            "frequency": "monthly", "term_ends": "2031-01-05", "original": "420000"})
        d = Debt.objects.get(owner=self.user)
        self.assertEqual((d.payment, d.term_ends, d.original_balance), (Decimal("2500.00"), date(2031, 1, 5), Decimal("420000")))
        # Renewal: new rate and payment.
        self.client.post(f"/networth/debt/{d.pk}/", {"method": "terms", "balance": "350000", "as_of": "2031-01-05",
                                                     "rate": "3.9", "rate_type": "fixed", "payment": "3500",
                                                     "frequency": "biweekly"})
        d.refresh_from_db()
        self.assertEqual((d.balance, d.rate_type, d.frequency, d.payment), (Decimal("350000"), "fixed", "biweekly", Decimal("3500")))
        page = self.client.get("/networth/").content.decode()
        self.assertIn("next payment", page)

    def test_past_balances_run_the_schedule_backwards(self):
        d = self.mortgage(original_balance=Decimal("420000"))
        before = calc.debt_balance(d, date(2026, 11, 20))
        self.assertGreater(before, 400000.0)
        # One payment back: forward again from there lands on today's balance.
        self.assertAlmostEqual(before + before * 0.045 * 30 / 365 - 2500.00, 400000.0, places=1)
        self.assertEqual(calc.debt_balance(d, date(2020, 1, 1)), 0.0)  # before the loan existed
