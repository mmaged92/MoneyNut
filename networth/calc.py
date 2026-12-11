"""Net worth maths: what you own, what you owe, by how quickly it turns into cash."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.db.models import Q, Sum

from trans.models import trans

import re

from .models import TIERS, TIER_NOTES, KINDS, Asset, Debt

# Until stock tracking exists, accounts are grouped by their name.
LOCKED_WORDS = re.compile(r"\b(rrsp|dpsp|rpp|lira|lif|pension|locked)\b", re.I)
INVEST_WORDS = re.compile(r"\b(tfsa|fhsa|resp|invest\w*|wealth\w*|stocks?|etfs?|brokerage|trading|questrade|wealthsimple)\b", re.I)
GROUP_CHOICES = [("auto", "Automatic (by name)"), ("cash", "Cash / bank account"),
                 ("invest", "Investment (easy to liquidate)"), ("locked", "Locked retirement")]
GROUP_TO_KIND = {"cash": ("cash", "liquid"), "invest": ("tfsa", "easy"), "locked": ("retirement", "locked")}


def account_group(account):
    """(kind, tier, chosen) for a bank-type account: chosen is the override key or 'auto'."""
    try:
        override = account.nw_group
    except Exception:
        override = None
    if override is not None:
        key = {"liquid": "cash", "easy": "invest", "locked": "locked"}.get(override.tier, "cash")
        return override.kind, override.tier, key
    try:
        inv = account.invest_account  # linked on the Investments page
    except Exception:
        inv = None
    if inv is not None:
        return ("retirement", "locked", "auto") if inv.locked else ("tfsa", "easy", "auto")
    name = account.account_name or ""
    if LOCKED_WORDS.search(name):
        return "retirement", "locked", "auto"
    if INVEST_WORDS.search(name):
        return "tfsa", "easy", "auto"
    return "cash", "liquid", "auto"

SIGN = {"income": 1, "transfer-in": 1, "transfer-out": -1, "expense": -1}
BANK_TYPES = ("Chequing", "Saving", "cash")
CARD_TYPES = ("Credit", "line of credit")
KIND_LABEL = dict(KINDS)


def _items(model, scope):
    """Personal: mine + household items. Family: household items only."""
    if scope.is_family:
        return model.objects.filter(family=scope.family)
    q = Q(owner=scope.user)
    if scope.family:
        q |= Q(family=scope.family)
    return model.objects.filter(q)


def assets_for(scope):
    return _items(Asset, scope).select_related("owner").prefetch_related("values")


def debts_for(scope):
    return _items(Debt, scope).select_related("owner")


def editable_assets(user):
    from budgetapp.scope import personal
    return _items(Asset, personal(user))


def editable_debts(user):
    from budgetapp.scope import personal
    return _items(Debt, personal(user))


def native_value(asset, day):
    """The amount as entered: in the asset's currency, or grams of gold."""
    for v in asset.values.all():  # newest first
        if v.date <= day:
            return float(v.value)
    return 0.0


def asset_value(asset, day, book=None):
    """Value in CAD: EGP/USD at that day's rate, gold grams × karat × that day's gold price."""
    amount = native_value(asset, day)
    if not amount:
        return 0.0
    if asset.unit == "grams":
        from .prices import GOLD, PriceBook
        book = book or PriceBook()
        per_gram = book.cad(GOLD, day)
        return amount * per_gram * (asset.karat or 24) / 24 if per_gram else 0.0
    if asset.currency and asset.currency != "CAD":
        from .prices import PriceBook
        book = book or PriceBook()
        rate = book.cad(asset.currency, day)
        return amount * rate if rate else 0.0
    return amount


def native_label(asset, day):
    """'250,000 EGP' or '85 g of 21k gold' for items not entered in CAD."""
    amount = native_value(asset, day)
    if asset.unit == "grams":
        return f"{amount:,.1f} g of {asset.karat or 24}k gold"
    if asset.currency and asset.currency != "CAD":
        return f"{amount:,.0f} {asset.currency}"
    return ""


def bank_balance(account, day):
    """Chequing / saving / cash balance at the end of ``day`` (every upload counts, whoever made it)."""
    start = account.Starting_balance_date
    if start and start > day:
        return 0.0
    qs = trans.objects.filter(Accounts_id=account, IO__in=SIGN.keys(), date__lte=day)
    if start:
        qs = qs.filter(date__gte=start)
    bal = float(account.Starting_balance or 0)
    for row in qs.values("IO").annotate(t=Sum("amount")):
        bal += SIGN[row["IO"]] * float(row["t"] or 0)
    return bal


def card_owed(account, day):
    """Estimated credit-card balance: purchases minus payments and refunds, never below 0."""
    owed = 0.0
    for row in (trans.objects.filter(Accounts_id=account, date__lte=day)
                .values("IO").annotate(t=Sum("amount"))):
        amount = float(row["t"] or 0)
        if row["IO"] in ("expense", "transfer-in"):
            owed += amount
        elif row["IO"] in ("credit card payment", "income", "refund or cashback", "transfer-out"):
            owed -= amount
    return max(owed, 0.0)


PERIODS_PER_YEAR = {"monthly": 12, "semi_monthly": 24, "biweekly": 26, "weekly": 52}


def payment_dates(debt, after=None):
    """Regular payment dates after the last one (``as_of``), forever."""
    k = 1
    while True:
        if debt.frequency == "weekly":
            d = debt.as_of + timedelta(days=7 * k)
        elif debt.frequency == "biweekly":
            d = debt.as_of + timedelta(days=14 * k)
        elif debt.frequency == "semi_monthly":
            d = debt.as_of + relativedelta(months=k // 2) + timedelta(days=15 * (k % 2))
        else:
            d = debt.as_of + relativedelta(months=k)
        k += 1
        if after is None or d > after:
            yield d


def _interest(debt, balance, start, end):
    """Interest between two payment dates. Variable: daily on the balance
    (actual/365), like the bank's "accrued interest". Fixed: Canadian
    semi-annual compounding, an equal amount each payment."""
    rate = float(debt.annual_rate or 0) / 100
    if not rate or end <= start:
        return 0.0
    if debt.rate_type == "fixed":
        n = PERIODS_PER_YEAR.get(debt.frequency, 12)
        return balance * ((1 + rate / 2) ** (2 / n) - 1)
    return balance * rate * (end - start).days / 365


def loan_schedule(debt, until):
    """[(date, interest, principal, balance after)] for payments up to ``until``."""
    rows, bal, prev, pay = [], float(debt.balance), debt.as_of, float(debt.payment)
    for d in payment_dates(debt):
        if d > until or bal <= 0:
            break
        interest = _interest(debt, bal, prev, d)
        principal = min(pay - interest, bal)
        bal = round(bal - principal, 2)
        rows.append((d, round(interest, 2), round(principal, 2), bal))
        prev = d
    return rows


def loan_info(debt, day):
    """Next payment, its interest/principal split, accrued interest and payoff
    date, for a debt with loan terms."""
    done = loan_schedule(debt, day)
    bal = done[-1][3] if done else float(debt.balance)
    last = done[-1][0] if done else debt.as_of
    nxt = next(payment_dates(debt, after=day), None)
    interest = _interest(debt, bal, last, nxt) if nxt else 0.0
    payoff, b, prev = None, bal, last
    for i, d in enumerate(payment_dates(debt, after=last)):
        if b <= 0 or i > 52 * 60:
            break
        principal = float(debt.payment) - _interest(debt, b, prev, d)
        if principal <= 0:
            break  # payment doesn't cover the interest: never paid off
        b -= principal
        prev = d
        if b <= 0:
            payoff = d
    return {"next_date": nxt, "next_interest": round(interest, 2),
            "next_principal": round(min(float(debt.payment) - interest, bal), 2),
            "accrued": round(_interest(debt, bal, last, day), 2) if debt.rate_type == "variable" else None,
            "payoff": payoff}


def _step_back(debt, d, k):
    if debt.frequency == "weekly":
        return d - timedelta(days=7 * k)
    if debt.frequency == "biweekly":
        return d - timedelta(days=14 * k)
    if debt.frequency == "semi_monthly":
        return d + relativedelta(months=(-k) // 2) + timedelta(days=15 * ((-k) % 2))
    return d - relativedelta(months=k)


def _balance_before(debt, day):
    """Past balance for the chart: the payment schedule run backwards from
    ``as_of``. Zero before the loan existed (balance above the original loan)."""
    bal, later, k = float(debt.balance), debt.as_of, 1
    original = float(debt.original_balance) if debt.original_balance else None
    while later > day and k < 52 * 40:
        earlier = _step_back(debt, debt.as_of, k)
        # bal = prev + interest(prev, earlier..later) - payment  ->  solve for prev
        unit = _interest(debt, 1.0, earlier, later)
        bal = (bal + float(debt.payment)) / (1 + unit)
        if original and bal > original * 1.001:
            return 0.0
        later, k = earlier, k + 1
    return round(bal, 2)


def debt_balance(debt, day, payments=None):
    """With loan terms: the balance after the last scheduled payment (what the
    bank shows as outstanding). Otherwise: balance on ``as_of``, plus monthly
    interest, minus payments found in the chosen category."""
    if day < debt.as_of and debt.uses_terms:
        return _balance_before(debt, day)
    if day < debt.as_of:
        return float(debt.balance)
    if debt.uses_terms:
        done = loan_schedule(debt, day)
        return max(done[-1][3], 0.0) if done else float(debt.balance)
    if payments is None:
        payments = debt_payments(debt)
    rate = float(debt.annual_rate or 0) / 100 / 12
    bal = float(debt.balance)
    cursor = debt.as_of
    while cursor < day:
        nxt = min(cursor + relativedelta(months=1), day)
        if nxt == cursor + relativedelta(months=1):
            bal += bal * rate  # a full month of interest
        bal -= sum(a for d, a in payments if cursor < d <= nxt)
        cursor = nxt
    return max(bal, 0.0)


def debt_payments(debt):
    """(date, amount) of payments in the debt's category, from what its owner can see."""
    if not debt.payment_category:
        return []
    from budgetapp.scope import personal
    rows = (personal(debt.owner).transactions()
            .filter(category_id__categories_name=debt.payment_category, date__gt=debt.as_of)
            .exclude(IO__in=["income", "transfer-in"])
            .values_list("date", "amount"))
    return [(d, float(a)) for d, a in rows]


def summary(scope, day=None):
    from .prices import PriceBook
    day = day or date.today()
    book = PriceBook()
    from invest import calc as inv
    inv_accounts = list(inv.accounts_for(scope))
    linked = {a.linked_account_id for a in inv_accounts if a.linked_account_id}
    accounts = [a for a in scope.accounts().select_related("user_id", "nw_group", "invest_account")
                if a.id not in linked]  # counted by their investments instead
    cards = [a for a in accounts if a.account_type in CARD_TYPES]
    others = [a for a in accounts if a.account_type not in CARD_TYPES]
    banks = [a for a in others if account_group(a)[1] == "liquid"]
    invested = [a for a in others if account_group(a)[1] != "liquid"]

    assets = []
    bank_total = sum(bank_balance(a, day) for a in banks)
    if banks:
        assets.append({"id": None, "name": "Bank accounts", "kind": "cash", "kind_label": "Chequing & savings",
                       "tier": "liquid", "value": round(bank_total, 2), "auto": True,
                       "detail": [{"name": a.account_name, "value": round(bank_balance(a, day), 2)} for a in banks]})
    for a in invested:
        kind, tier, _ = account_group(a)
        assets.append({"id": None, "name": a.account_name, "kind": kind, "kind_label": KIND_LABEL.get(kind, kind),
                       "tier": tier, "value": round(bank_balance(a, day), 2), "auto": True})
    for a in inv_accounts:
        assets.append({"id": None, "name": a.name, "kind": "retirement" if a.locked else "tfsa",
                       "kind_label": a.get_kind_display() + " · Investments", "tier": "locked" if a.locked else "easy",
                       "value": round(inv.account_value(a, day), 2), "auto": True})
    for a in assets_for(scope):
        latest = a.values.all()[0] if a.values.all() else None
        assets.append({"id": a.id, "name": a.name, "kind": a.kind, "kind_label": KIND_LABEL.get(a.kind, a.kind),
                       "tier": a.tier, "value": round(asset_value(a, day, book), 2), "auto": False,
                       "native": native_label(a, day),
                       "shared": a.family_id is not None, "owner": a.owner.first_name or a.owner.username,
                       "updated": latest.date if latest else None})

    debts = []
    for d in debts_for(scope):
        debts.append({"id": d.id, "name": d.name, "kind": d.kind, "value": round(debt_balance(d, day), 2),
                      "start": float(d.balance), "as_of": d.as_of, "rate": d.annual_rate,
                      "rate_type": d.get_rate_type_display(), "term_ends": d.term_ends,
                      "payment": float(d.payment) if d.payment else None, "frequency": d.get_frequency_display(),
                      "loan": loan_info(d, day) if d.uses_terms else None,
                      "category": d.payment_category, "shared": d.family_id is not None, "auto": False})
    card_total = sum(card_owed(a, day) for a in cards)
    if cards:
        debts.append({"id": None, "name": "Credit cards", "kind": "card", "value": round(card_total, 2), "auto": True,
                      "detail": [{"name": a.account_name, "value": round(card_owed(a, day), 2)} for a in cards]})

    total_assets = round(sum(a["value"] for a in assets), 2)
    total_debts = round(sum(d["value"] for d in debts), 2)
    by_tier = defaultdict(float)
    for a in assets:
        by_tier[a["tier"]] += a["value"]
    tiers = []
    for key, label in TIERS:
        value = round(by_tier[key], 2)
        tiers.append({"key": key, "label": label, "note": TIER_NOTES[key], "value": value,
                      "pct": round(value * 100 / total_assets, 1) if total_assets else 0})
    quick = round(by_tier["liquid"] + by_tier["easy"], 2)
    retirement = round(sum(a["value"] for a in assets if a["kind"] == "retirement"), 2)
    assets.sort(key=lambda a: -a["value"])
    debts.sort(key=lambda d: -d["value"])
    for t in tiers:  # what makes up each slice of the liquidity chart
        t["items"] = [{"name": a["name"], "kind_label": a["kind_label"], "native": a.get("native") or "",
                       "auto": a["auto"], "value": a["value"],
                       "pct": round(a["value"] * 100 / t["value"], 1) if t["value"] else 0}
                      for a in assets if a["tier"] == t["key"] and a["value"]]
    biggest = max(assets, key=lambda a: a["value"], default=None)
    return {
        "day": day, "assets": assets, "debts": debts, "tiers": tiers,
        "total_assets": total_assets, "total_debts": total_debts,
        "net_worth": round(total_assets - total_debts, 2), "quick": quick, "retirement": retirement,
        "retirement_pct": round(retirement * 100 / total_assets, 1) if total_assets else 0,
        "quick_pct": round(quick * 100 / total_assets, 1) if total_assets else 0,
        "biggest": biggest,
    }


def history(scope, months=12, today=None):
    """Assets, debts and net worth at the end of each of the last ``months`` months (plus today)."""
    today = today or date.today()
    from invest import calc as inv
    inv_accounts = list(inv.accounts_for(scope))
    linked = {a.linked_account_id for a in inv_accounts if a.linked_account_id}
    accounts = [a for a in scope.accounts() if a.id not in linked]
    banks = [a for a in accounts if a.account_type not in CARD_TYPES]
    cards = [a for a in accounts if a.account_type in CARD_TYPES]
    assets = list(assets_for(scope))
    debts = [(d, [] if d.uses_terms else debt_payments(d)) for d in debts_for(scope)]
    from .prices import PriceBook
    book = PriceBook()
    days = []
    first = today.replace(day=1)
    for i in range(months - 1, 0, -1):
        days.append((first - relativedelta(months=i - 1)) - timedelta(days=1))
    days.append(today)
    out = []
    for day in days:
        a = (sum(bank_balance(x, day) for x in banks) + sum(asset_value(x, day, book) for x in assets)
             + sum(inv.account_value(x, day) for x in inv_accounts))
        d = sum(card_owed(x, day) for x in cards) + sum(debt_balance(x, day, p) for x, p in debts)
        out.append({"label": day.strftime("%b %Y") if day != today else "Today",
                    "assets": round(a, 2), "debts": round(d, 2), "net": round(a - d, 2)})
    return out
