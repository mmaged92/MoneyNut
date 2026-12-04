"""Values, gains and the chart for the Investments page (and Net worth)."""
from bisect import bisect_right
from datetime import date, timedelta

from django.db.models import Q

from .models import SECTION_KINDS, Contribution, Holding, InvestAccount


def in_section(qs, section=None):
    """Only the accounts on one tab (TFSA, RRSP, RPP, DPSP, Non-registered); None: all."""
    if section in SECTION_KINDS:
        return qs.filter(kind__in=SECTION_KINDS[section])
    return qs


def accounts_for(scope, section=None):
    """Personal: mine + household accounts. Family: household accounts only."""
    if scope.is_family:
        q = Q(family=scope.family)
    else:
        q = Q(owner=scope.user)
        if scope.family:
            q |= Q(family=scope.family)
    return (in_section(InvestAccount.objects.filter(q), section).select_related("owner", "linked_account")
            .prefetch_related("holdings__values", "contributions__trans"))


def editable_accounts(user):
    from budgetapp.scope import personal
    return accounts_for(personal(user))


def editable_holdings(user):
    return Holding.objects.filter(account__in=editable_accounts(user))


class Series:
    """A holding's values by date, for quick 'value on day' lookups."""

    def __init__(self, holding):
        rows = sorted(holding.values.all(), key=lambda v: (v.date, v.id))
        self.dates = [v.date for v in rows]
        self.values = [float(v.value) for v in rows]
        self.rows = rows

    def on(self, day):
        i = bisect_right(self.dates, day) - 1
        return self.values[i] if i >= 0 else None

    def latest(self):
        return self.rows[-1] if self.rows else None


def holding_value(holding, day=None, series=None):
    day = day or date.today()
    if day < holding.bought_on:
        return 0.0
    series = series or Series(holding)
    v = series.on(day)
    return float(holding.cost) if v is None else v


def account_value(account, day=None):
    """Holdings value plus money moved in but not invested yet."""
    day = day or date.today()
    held = [h for h in account.holdings.all() if h.bought_on <= day]
    value = sum(holding_value(h, day) for h in held)
    cost = sum(float(h.cost) for h in held)
    moved = sum(float(c.amount) for c in account.contributions.all() if c.date <= day)
    return value + max(moved - cost, 0.0)


def _pct(gain, base):
    return round(gain * 100 / base, 2) if base else 0.0


def summary(scope, today=None, section=None):
    today = today or date.today()
    accounts = []
    totals = {"value": 0.0, "cost": 0.0, "moved": 0.0, "cash": 0.0}
    for acc in accounts_for(scope, section):
        rows = []
        for h in acc.holdings.all():
            s = Series(h)
            last = s.latest()
            value = holding_value(h, today, s)
            cost = float(h.cost)
            rows.append({
                "h": h, "value": round(value, 2), "cost": round(cost, 2), "gain": round(value - cost, 2),
                "pct": _pct(value - cost, cost),
                "price": last.price if last and last.price is not None else None,
                "updated": last.date if last else h.bought_on,
                "source": last.source if last else "",
                "stale": h.auto and (not last or last.date < today - timedelta(days=4)),
            })
        rows.sort(key=lambda r: -r["value"])
        value = sum(r["value"] for r in rows)
        cost = sum(r["cost"] for r in rows)
        contributions = list(acc.contributions.all())
        moved = sum(float(c.amount) for c in contributions)
        cash = max(moved - cost, 0.0)
        accounts.append({
            "a": acc, "rows": rows, "value": round(value + cash, 2), "holdings_value": round(value, 2),
            "cost": round(cost, 2), "gain": round(value - cost, 2), "pct": _pct(value - cost, cost),
            "moved": round(moved, 2), "cash": round(cash, 2), "contributions": contributions,
        })
        totals["value"] += value + cash
        totals["cost"] += cost
        totals["moved"] += moved
        totals["cash"] += cash
    gain = totals["value"] - totals["cash"] - totals["cost"]
    return {
        "accounts": accounts,
        "total_value": round(totals["value"], 2), "total_cost": round(totals["cost"], 2),
        "total_gain": round(gain, 2), "total_pct": _pct(gain, totals["cost"]),
        "total_moved": round(totals["moved"], 2), "total_cash": round(totals["cash"], 2),
        "holdings_count": sum(len(a["rows"]) for a in accounts),
    }


def chart(scope, today=None, section=None):
    """Value of all holdings vs what you paid, from the first purchase to today."""
    today = today or date.today()
    holdings = [h for acc in accounts_for(scope, section) for h in acc.holdings.all()]
    if not holdings:
        return []
    start = max(min(h.bought_on for h in holdings), today - timedelta(days=5 * 365))
    span = (today - start).days
    step = 1 if span <= 62 else 7 if span <= 730 else 30
    days, d = [], today
    while d > start:
        days.append(d)
        d -= timedelta(days=step)
    days.append(start)
    days.reverse()
    series = {h.id: Series(h) for h in holdings}
    out = []
    for day in days:
        value = sum(holding_value(h, day, series[h.id]) for h in holdings)
        cost = sum(float(h.cost) for h in holdings if h.bought_on <= day)
        out.append({"label": day.strftime("%b %d, %Y") if day != today else "Today",
                    "value": round(value, 2), "cost": round(cost, 2), "gain": round(value - cost, 2)})
    return out


def dashboard_parts(scope):
    """Dashboard "Accounts balance": bank accounts + TFSA + RRSP (at their investment value).
    A bank account linked to an investment account counts once, at its investment value."""
    from accounts.balance import refresh_balances
    accounts = list(accounts_for(scope))
    linked = [a.linked_account_id for a in accounts if a.linked_account_id]
    banks = scope.accounts().filter(account_type__in=["Chequing", "Saving"]).exclude(id__in=linked)
    bank = float(refresh_balances(banks, Q()))
    tfsa = sum(account_value(a) for a in accounts if a.section == "tfsa")
    rrsp = sum(account_value(a) for a in accounts if a.section == "rrsp")
    return {"banks": round(bank, 2), "tfsa": round(tfsa, 2), "rrsp": round(rrsp, 2),
            "total": round(bank + tfsa + rrsp, 2),
            "has_tfsa": any(a.section == "tfsa" for a in accounts),
            "has_rrsp": any(a.section == "rrsp" for a in accounts)}
