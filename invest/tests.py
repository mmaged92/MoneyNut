from datetime import date, datetime, time, timedelta, timezone as dt_tz
from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from budgetapp.scope import PERSONAL, Scope, for_reports
from expense.test_review import TEST_STORAGES, register
from networth.models import Price
from target.models import categories_table
from trans.models import trans

from . import calc, prices
from .models import Contribution, Holding, HoldingValue, InvestAccount

QUOTES = {"XEQT.TO": (40.0, "CAD", "iShares Core Equity ETF"), "VOO": (500.0, "USD", "Vanguard S&P 500 ETF")}
PAST = {"XEQT.TO": 30.0, "VOO": 400.0}


SEARCH = {"quotes": [
    {"symbol": "XEQT.NE", "shortname": "ISHARES CORE EQUITY", "exchDisp": "NEO", "quoteType": "ETF"},
    {"symbol": "XEQT.TO", "longname": "iShares Core Equity ETF Portfolio", "exchDisp": "Toronto", "quoteType": "ETF"},
    {"symbol": "XEQT=F", "shortname": "Futures", "exchDisp": "CME", "quoteType": "FUTURE"},
    {"symbol": "VOO", "longname": "Vanguard S&P 500 ETF", "exchDisp": "NYSEArca", "quoteType": "ETF"},
]}


def fake_yahoo(url):
    u = urlparse(url)
    if "/finance/search" in u.path:
        return SEARCH
    symbol = u.path.rsplit("/", 1)[-1]
    if symbol not in QUOTES:
        return {"chart": {"result": None, "error": {"code": "Not Found"}}}
    price, cur, name = QUOTES[symbol]
    q = parse_qs(u.query)
    meta = {"currency": cur, "regularMarketPrice": price, "longName": name, "gmtoffset": 0}
    if "period1" in q:
        p1, p2 = int(q["period1"][0]), int(q["period2"][0])
        step = 7 * 86400 if q.get("interval") == ["1wk"] else 86400
        stamps = list(range(p1, p2, step))
        return {"chart": {"result": [{"meta": meta, "timestamp": stamps,
                                      "indicators": {"quote": [{"close": [PAST[symbol]] * len(stamps)}]}}]}}
    return {"chart": {"result": [{"meta": meta}]}}


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
@mock.patch("invest.prices._get_json", side_effect=fake_yahoo)
class InvestmentTests(TestCase):
    def setUp(self):
        self.user = register(self.client, "ines")
        Price.objects.create(date=date.today(), code="USD", cad=Decimal("1.4"))
        self.acc = InvestAccount.objects.create(owner=self.user, name="TFSA – Wealthsimple", kind="tfsa")

    def add(self, **data):
        return self.client.post("/investments/holding/add/", {"account": self.acc.id, **data})

    def test_auto_from_the_day_bought(self, _):
        bought = date.today() - timedelta(days=60)
        self.add(mode="auto", symbol="xeqt", exchange="TO", start="bought", units="100", bought_on=bought.isoformat())
        h = Holding.objects.get()
        self.assertEqual(h.symbol, "XEQT.TO")
        self.assertEqual(h.name, "iShares Core Equity ETF")
        self.assertEqual(h.cost, Decimal("3000.00"))  # 100 units at 30 that day
        s = calc.summary(Scope(self.user, PERSONAL))
        self.assertEqual(s["total_value"], 4000)
        self.assertEqual(s["total_gain"], 1000)
        self.assertAlmostEqual(s["total_pct"], 33.33)
        self.assertTrue(h.values.filter(source=HoldingValue.HISTORY).count() > 3)  # weekly history
        self.assertTrue(len(calc.chart(Scope(self.user, PERSONAL))) > 5)

    def test_auto_from_todays_value_works_out_the_units(self, _):
        self.add(mode="auto", symbol="XEQT", exchange="TO", start="value", value="2000")
        h = Holding.objects.get()
        self.assertEqual(h.units, Decimal("50"))
        self.assertEqual(calc.summary(Scope(self.user, PERSONAL))["total_gain"], 0)

    def test_us_stock_is_converted_to_cad(self, _):
        self.add(mode="auto", symbol="VOO", exchange="US", start="value", units="2")
        self.assertEqual(calc.summary(Scope(self.user, PERSONAL))["total_value"], 1400)  # 2 × 500 USD × 1.4

    def test_unknown_symbol_says_so(self, _):
        res = self.add(mode="auto", symbol="NOPE", exchange="US", start="value", units="2")
        self.assertEqual(res.status_code, 302)
        self.assertFalse(Holding.objects.exists())

    def test_manual_holding_and_updates(self, _):
        self.add(mode="manual", name="Company shares", start="bought", paid="1000",
                 bought_on=(date.today() - timedelta(days=30)).isoformat(), value="1050")
        h = Holding.objects.get()
        self.assertFalse(h.auto)
        self.client.post(f"/investments/holding/{h.id}/", {"value": "1200", "date": date.today().isoformat(), "mode": "manual"})
        s = calc.summary(Scope(self.user, PERSONAL))
        self.assertEqual(s["total_value"], 1200)
        self.assertEqual(s["total_gain"], 200)
        self.assertEqual(prices.update_all(force=True), "nothing to update")  # manual ones are left alone

    def test_daily_update_after_5pm(self, _):
        self.add(mode="auto", symbol="XEQT", exchange="TO", start="value", units="10")
        HoldingValue.objects.filter(source=HoldingValue.AUTO).delete()
        from django.utils import timezone
        evening = timezone.localtime().replace(hour=18)
        morning = timezone.localtime().replace(hour=9)
        self.assertFalse(prices.due(morning))
        self.assertTrue(prices.due(evening))
        self.assertEqual(prices.update_all(), "updated 1")
        self.assertFalse(prices.due(evening))

    def test_mark_money_as_investment(self, _):
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        cheq = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                       Starting_balance=5000, Starting_balance_date=date.today() - timedelta(days=30))
        c = categories_table.objects.filter(user_id=self.user).first()
        t = trans.objects.create(user_id=self.user, description="WEALTHSIMPLE TFSA", date=date.today(), amount=500,
                                 category_id=c, main_category_id=c.main_category_id, IO="expense", Accounts_id=cheq)
        page = self.client.get("/investments/")
        self.assertContains(page, "WEALTHSIMPLE TFSA")  # suggested
        self.client.post("/investments/mark/", {"trans": t.id, "account": self.acc.id})
        t.refresh_from_db()
        self.assertEqual(t.IO, "transfer-out")  # no longer spending
        s = calc.summary(Scope(self.user, PERSONAL))
        self.assertEqual(s["total_moved"], 500)
        self.assertEqual(s["total_value"], 500)  # not invested yet
        self.client.post(f"/investments/money/{Contribution.objects.get().id}/delete/")
        t.refresh_from_db()
        self.assertEqual(t.IO, "expense")

    def test_net_worth_uses_investments_for_linked_accounts(self, _):
        from networth import calc as nw
        bank = Bank.objects.create(Bank="WS", user_id=self.user)
        tfsa = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="My TFSA",
                                       Starting_balance=999, Starting_balance_date=date.today() - timedelta(days=5))
        rrsp_bank = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="Group plan",
                                            Starting_balance=100, Starting_balance_date=date.today() - timedelta(days=5))
        self.acc.linked_account = tfsa
        self.acc.save()
        rrsp = InvestAccount.objects.create(owner=self.user, name="RRSP", kind="rrsp", linked_account=rrsp_bank)
        self.add(mode="auto", symbol="XEQT", exchange="TO", start="value", units="10")  # 400
        self.client.post("/investments/holding/add/", {"account": rrsp.id, "mode": "manual", "name": "Pension fund",
                                                        "start": "value", "value": "7000"})
        tiers = {t["key"]: t["value"] for t in nw.summary(Scope(self.user, PERSONAL))["tiers"]}
        self.assertEqual(tiers["easy"], 400)  # not the 999 bank balance
        self.assertEqual(tiers["locked"], 7000)
        # The linked RRSP account is left out of the spending reports
        self.assertNotIn(rrsp_bank, for_reports(Scope(self.user, PERSONAL)).accounts())
        self.assertEqual(self.client.get("/networth/").status_code, 200)

    def test_one_tab_per_type(self, _):
        dcpp = InvestAccount.objects.create(owner=self.user, name="Sun Life DCPP", kind="dcpp")
        self.client.post("/investments/holding/add/", {"account": dcpp.id, "mode": "manual", "name": "Balanced Fund",
                                                        "start": "value", "value": "25000", "section": "rpp"})
        for name, kind in [("My RRSP", "rrsp"), ("Work group TFSA", "gtfsa"), ("Company DPSP", "dpsp"),
                           ("Questrade", "nonreg")]:
            InvestAccount.objects.create(owner=self.user, name=name, kind=kind)
        where = {"/investments/": ["TFSA – Wealthsimple", "Work group TFSA"], "/investments/rrsp/": ["My RRSP"],
                 "/investments/rpp/": ["Sun Life DCPP"], "/investments/dpsp/": ["Company DPSP"],
                 "/investments/non-registered/": ["Questrade"]}
        everyone = [n for names in where.values() for n in names]
        for url, names in where.items():
            page = self.client.get(url)
            for n in everyone:
                (self.assertContains if n in names else self.assertNotContains)(page, n)
        self.assertEqual(self.client.get("/investments/nope/").status_code, 404)
        self.assertRedirects(self.client.get("/investments/retirement/"), "/investments/rrsp/", fetch_redirect_response=False)
        self.assertEqual(calc.summary(Scope(self.user, PERSONAL), section="rpp")["total_value"], 25000)
        # Changing the type moves it to that tab
        res = self.client.post(f"/investments/account/{self.acc.id}/", {"kind": "grsp", "section": "tfsa"})
        self.assertRedirects(res, "/investments/rrsp/", fetch_redirect_response=False)

    def test_dashboard_balance_is_banks_plus_tfsa_and_rrsp(self, _):
        bank = Bank.objects.create(Bank="TD", user_id=self.user)
        start = date.today() - timedelta(days=5)
        Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Chequing", account_name="Main",
                                Starting_balance=1000, Starting_balance_date=start)
        tfsa_cash = Accounts.objects.create(user_id=self.user, Bank=bank, account_type="Saving", account_name="WS TFSA",
                                            Starting_balance=999, Starting_balance_date=start)
        self.acc.linked_account = tfsa_cash
        self.acc.save()
        self.add(mode="auto", symbol="XEQT", exchange="TO", start="value", units="10")  # TFSA worth 400
        rrsp = InvestAccount.objects.create(owner=self.user, name="RRSP", kind="rrsp")
        dpsp = InvestAccount.objects.create(owner=self.user, name="DPSP", kind="dpsp")
        for acc, value in [(rrsp, "7000"), (dpsp, "3000")]:
            self.client.post("/investments/holding/add/", {"account": acc.id, "mode": "manual", "name": "Fund",
                                                            "start": "value", "value": value})
        # 1000 bank + 400 TFSA (not its 999 cash) + 7000 RRSP; not the DPSP
        self.assertEqual(self.client.get("/expense/dashboard/current_balance/").json(), "8,400.00$")
        page = self.client.get("/expense/dashboard/")
        self.assertEqual(page.context["balance_parts"]["rrsp"], 7000)
        self.assertContains(page, "mn-balance-parts")

    def test_rpp_is_an_investment_plan(self, _):
        import importlib
        old = InvestAccount.objects.create(owner=self.user, name="Company RPP", kind="other")
        importlib.import_module("invest.migrations.0003_account_types").move_rpp_to_plans(
            __import__("django.apps", fromlist=["apps"]).apps, None)
        old.refresh_from_db()
        self.assertEqual(old.kind, "rpp")
        self.assertEqual(old.section, "rpp")
        self.assertTrue(old.locked)
        self.client.post("/investments/account/add/", {"name": "Sun Life RPP", "kind": "tfsa"})
        self.assertEqual(InvestAccount.objects.get(name="Sun Life RPP").kind, "rpp")
        self.assertContains(self.client.get("/investments/rpp/"), "Company RPP")

    def test_search_by_name(self, _):
        prices._search_cache.clear()
        res = self.client.get("/investments/search/", {"q": "ishares core"}).json()["results"]
        self.assertEqual([r["symbol"] for r in res], ["XEQT.NE", "XEQT.TO", "VOO"])  # no futures
        self.assertEqual((res[1]["base"], res[1]["market"]), ("XEQT", "TO"))
        self.assertEqual((res[2]["base"], res[2]["market"]), ("VOO", "US"))
        self.assertEqual(self.client.get("/investments/search/", {"q": "x"}).json()["results"], [])

    def test_others_cannot_edit(self, _):
        self.add(mode="auto", symbol="XEQT", exchange="TO", start="value", units="10")
        h = Holding.objects.get()
        self.client.logout()
        register(self.client, "other")
        self.assertEqual(self.client.post(f"/investments/holding/{h.id}/", {"delete": "1"}).status_code, 404)
        self.assertEqual(self.client.post(f"/investments/account/{self.acc.id}/", {"delete": "1"}).status_code, 404)
        self.assertTrue(Holding.objects.exists())
        self.assertEqual(self.client.get("/investments/").status_code, 200)
