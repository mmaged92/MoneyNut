"""Insights: upcoming bills, this month vs usual, balance trend and an end-of-month forecast."""
from collections import defaultdict
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django.db.models import Q, Sum

from accounts.balance import refresh_balances
from accounts.models import Accounts
from saving.models import expectedIncome
from target.models import budget_target
from trans.models import trans
from trans.services import recurring_charges

from . import reports
from budgetapp.scope import for_reports

PERIOD_DAYS = {"weekly": 7, "every 2 weeks": 14, "twice a month": 15.22, "monthly": 30.44, "yearly": 365}
NOT_SPENDING = ['credit card payment', 'refund or cashback', 'transfer', 'income']


def _month_bounds(day):
    first = day.replace(day=1)
    return first, first + relativedelta(months=1) - timedelta(days=1)


def upcoming_bills(user, days=30, today=None):
    """Recurring charges still active, with their next expected dates within ``days``."""
    scope = for_reports(user)
    today = today or date.today()
    horizon = today + timedelta(days=days)
    bills = []
    for item in recurring_charges(scope):
        period = PERIOD_DAYS[item["frequency"]]
        last = item["last_date"]
        if (today - last).days > period * 1.5 + 5:
            continue  # stopped: missed more than one cycle
        n = 1
        due = last + timedelta(days=round(period))
        while due < today - timedelta(days=3):
            n += 1
            due = last + timedelta(days=round(period * n))
        while due <= horizon:
            bills.append({**item, "due": due, "overdue": due < today})
            n += 1
            due = last + timedelta(days=round(period * n))
    return sorted(bills, key=lambda b: b["due"])


def spending_vs_usual(user, today=None, months=3):
    """This month's spending per category against the average of the previous ``months`` months."""
    today = today or date.today()
    first, last = _month_bounds(today)
    hist_start = first - relativedelta(months=months)
    base = for_reports(user).transactions().filter(IO='expense').exclude(category_id__categories_name__in=NOT_SPENDING)

    def by_category(start, end):
        return {r['category_id__categories_name'] or 'unassigned': float(r['total'] or 0)
                for r in base.filter(date__range=(start, end)).values('category_id__categories_name').annotate(total=Sum('amount'))}

    now = by_category(first, last)
    before = by_category(hist_start, first - timedelta(days=1))
    # Compare like with like: so far this month vs the same share of a usual month.
    share = today.day / last.day
    rows = []
    for name in set(now) | set(before):
        usual = before.get(name, 0) / months
        expected_by_now = usual * share
        spent = now.get(name, 0)
        if usual == 0 and spent == 0:
            continue
        rows.append({"category": name, "spent": round(spent, 2), "usual_month": round(usual, 2),
                     "usual_by_today": round(expected_by_now, 2), "difference": round(spent - expected_by_now, 2),
                     "difference_abs": round(abs(spent - expected_by_now), 2)})
    rows.sort(key=lambda r: -abs(r["difference"]))
    return rows


def balance_trend(user, months=12, today=None):
    """Chequing + Saving balance at the end of each of the last ``months`` months."""
    today = today or date.today()
    points = []
    cache = {}
    for i in range(months - 1, -1, -1):
        d = today - relativedelta(months=i)
        if d.year not in cache:
            cache[d.year] = reports.balance_by_month(for_reports(user), d.year)
        value = list(cache[d.year][d.month - 1].values())[0]
        points.append({"label": d.strftime("%b %Y"), "y": float(value)})
    return points


def month_forecast(user, today=None):
    """Rough balance at the end of this month: today's balance + expected income - bills - budget left."""
    scope = for_reports(user)
    today = today or date.today()
    _, last = _month_bounds(today)
    accounts = scope.accounts().filter(account_type__in=['Chequing', 'Saving'])
    balance = float(refresh_balances(accounts, Q()))
    income_left = float(expectedIncome.objects.filter(scope.sq, date__gt=today, date__lte=last).aggregate(
        t=Sum('Expected_income'))['t'] or 0)
    bills = [b for b in upcoming_bills(scope, days=(last - today).days, today=today) if not b["overdue"]]
    bills_total = sum(b["typical_amount"] for b in bills)
    first, _ = _month_bounds(today)
    # Budget still expected to be spent in categories that aren't fixed bills.
    budget_left = 0
    targets = defaultdict(lambda: 0)
    for r in (budget_target.objects.filter(scope.bq, date__range=(first, last), category_id__Fixed_fees=False)
              .values('category_id__categories_name').annotate(t=Sum('target'))):
        targets[r['category_id__categories_name']] += r['t'] or 0
    spent = {r['category_id__categories_name']: r['t'] or 0 for r in scope.transactions().filter(
        IO='expense', date__range=(first, today), category_id__categories_name__in=list(targets.keys()))
        .values('category_id__categories_name').annotate(t=Sum('amount'))}
    for cat, target in targets.items():
        budget_left += float(max(target - spent.get(cat, 0), 0))
    end = balance + income_left - bills_total - budget_left
    return {"today": round(balance, 2), "income_left": round(income_left, 2), "bills_left": round(bills_total, 2),
            "budget_left": round(budget_left, 2), "end_of_month": round(end, 2), "end_of_month_abs": round(abs(end), 2),
            "month_end": last}
