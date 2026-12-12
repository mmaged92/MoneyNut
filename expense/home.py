"""Numbers for the Home page: what is left to spend, budget bars and the acorn stash."""
from datetime import timedelta
from math import floor

from dateutil.relativedelta import relativedelta
from django.db.models import Sum

from target.models import budget_target
from trans.models import trans

NOT_SPENDING = ['credit card payment', 'refund or cashback', 'transfer', 'income']
ACORN_SIZES = [10, 50, 100, 500, 1000, 2000, 5000, 10000, 50000, 100000]
MAX_ACORNS = 36


def month_budget(scope, today):
    """This month's budget: totals, what is left per day, and one row per category."""
    first = today.replace(day=1)
    last = first + relativedelta(months=1) - timedelta(days=1)
    spent = {r['category_id__categories_name'] or 'unassigned': float(r['t'] or 0)
             for r in trans.objects.filter(scope.tq, IO='expense', date__range=(first, last))
             .exclude(category_id__categories_name__in=NOT_SPENDING)
             .values('category_id__categories_name').annotate(t=Sum('amount'))}
    target = {r['category_id__categories_name']: float(r['t'] or 0)
              for r in budget_target.objects.filter(scope.bq, date__range=(first, last))
              .exclude(category_id__categories_name__in=NOT_SPENDING)
              .values('category_id__categories_name').annotate(t=Sum('target'))}
    total_spent, total_target = sum(spent.values()), sum(target.values())
    days = (last - today).days + 1
    left = total_target - total_spent
    rows = []
    for name in set(spent) | set(target):
        s, t = spent.get(name, 0), target.get(name, 0)
        if s or t:
            rows.append({"name": name, "spent": s, "target": t, "left": t - s, "over": s - t,
                         "state": "none" if not t else "over" if s > t else "ok",
                         "pct": max(0, min(100, round(s * 100 / t))) if t else 0})
    # Over budget first, then the biggest budgets, then spending without a budget.
    rows.sort(key=lambda r: ({"over": 0, "ok": 1, "none": 2}[r["state"]], -max(r["target"], r["spent"])))
    return {"spent": total_spent, "target": total_target, "left": left, "over": -left,
            "per_day": left / days, "last": last, "days": days, "rows": rows[:7], "more": rows[7:],
            "used_pct": round(total_spent * 100 / total_target) if total_target else 0,
            "month_pct": round(today.day * 100 / last.day)}


def stash(parts):
    """Burrows for bank, TFSA and RRSP. Every acorn is worth the same round amount."""
    burrows = [("Bank accounts", parts["banks"], "accounts_view", True),
               ("TFSA", parts["tfsa"], "investments", parts["has_tfsa"]),
               ("RRSP", parts["rrsp"], "investments", parts["has_rrsp"])]
    burrows = [b for b in burrows if b[3]]
    biggest = max((b[1] for b in burrows), default=0)
    acorn = next((a for a in ACORN_SIZES if biggest / a <= MAX_ACORNS), ACORN_SIZES[-1])
    total = sum(max(0, b[1]) for b in burrows) or 1
    return {"total": parts["total"], "acorn": acorn, "burrows": [
        {"name": n, "value": v, "url": u, "acorns": range(min(MAX_ACORNS, max(0, floor(v / acorn)))),
         "grow": round(25 + 45 * max(0, v) / total)} for n, v, u, _ in burrows]}
