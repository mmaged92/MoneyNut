"""Fast annual report calculations shared by personal and family views.

``scope`` is the filter that picks whose data to use, e.g. {'user_id': user} or
{'family_id': family}. Each function returns exactly what the old per-month,
per-category loops returned, using a few grouped queries instead of hundreds.
"""
from collections import defaultdict
from datetime import date

from django.db.models import Sum
from django.db.models.functions import ExtractMonth

from accounts.models import Accounts
from target.models import budget_target, categories_table
from trans.models import trans

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December']
SHORT = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
SPECIAL = ['credit card payment', 'refund or cashback', 'transfer', 'income']
SIGN = {'income': 1, 'transfer-in': 1, 'transfer-out': -1, 'expense': -1}


def _report_categories(scope):
    return list(categories_table.objects.filter(**scope).exclude(categories_name__in=SPECIAL))


def _status(target, actual):
    if target > actual:
        return "Under Budget"
    if target < actual:
        return "Over Budget"
    return "On Budget"


def annual_actual(scope, year):
    start, end = date(year, 1, 1), date(year, 12, 31)
    spent = defaultdict(lambda: 0)            # (category_id, month) -> total
    for row in (trans.objects.filter(**scope, IO='expense', date__range=(start, end))
                .annotate(m=ExtractMonth('date')).values('category_id', 'm').annotate(total=Sum('amount'))):
        spent[(row['category_id'], row['m'])] += row['total'] or 0
    targets = dict(budget_target.objects.filter(**scope, date__range=(start, end))
                   .values('category_id').annotate(total=Sum('target')).values_list('category_id', 'total'))
    special_ids = set(categories_table.objects.filter(**scope, categories_name__in=SPECIAL).values_list('id', flat=True))

    rows = []
    for category in _report_categories(scope):
        months = {SHORT[m - 1]: round(spent[(category.id, m)], 2) for m in range(1, 13)}
        actual = sum(spent[(category.id, m)] for m in range(1, 13))
        target = targets.get(category.id) or 0
        if actual == 0 and target == 0:
            continue
        status = "-" if category.categories_name == "unassigned" else _status(target, actual)
        rows.append({"category": category.categories_name, **months, 'Total_Actual': round(actual, 2),
                     'Total_Target': round(target, 2), 'Status': status})

    month_totals = defaultdict(lambda: 0)
    for (cat_id, m), total in spent.items():
        if cat_id not in special_ids:
            month_totals[m] += total
    actual_total = sum(month_totals.values())
    target_total = budget_target.objects.filter(**scope, year=year).aggregate(t=Sum('target'))['t'] or 0
    rows.append({"category": "Total", **{SHORT[m - 1]: round(month_totals[m], 2) for m in range(1, 13)},
                 'Total_Actual': round(actual_total, 2), 'Total_Target': target_total,
                 'Status': _status(target_total, actual_total)})
    return rows


def annual_target(scope, year):
    by_month = defaultdict(lambda: 0)          # (category_id, month name) -> target
    for row in (budget_target.objects.filter(**scope, year=year)
                .values('category_id', 'month').annotate(total=Sum('target'))):
        by_month[(row['category_id'], row['month'])] += row['total'] or 0
    yearly = dict(budget_target.objects.filter(**scope, year=year)
                  .values('category_id').annotate(total=Sum('target')).values_list('category_id', 'total'))

    rows = []
    for category in _report_categories(scope):
        total = yearly.get(category.id) or 0
        if total == 0:
            continue
        row = {"category": category.categories_name}
        for i, name in enumerate(MONTHS):
            value = by_month[(category.id, name)]
            if value:
                row[SHORT[i]] = value
        row['Total_Target'] = round(total, 2)
        rows.append(row)

    totals = {"category": "Total"}
    for i, name in enumerate(MONTHS):
        totals[SHORT[i]] = sum(v for (c, m), v in by_month.items() if m == name)
    totals['Total_Target'] = sum(yearly.values()) if yearly else 0
    rows.append(totals)
    return rows


def balance_by_month(scope, year):
    """Combined Chequing + Saving balance at the end of each month of ``year``."""
    accounts = list(Accounts.objects.filter(**scope, account_type__in=['Chequing', 'Saving']))
    start = date(year, 1, 1)
    flows = trans.objects.filter(**scope, Accounts_id__in=accounts, IO__in=SIGN.keys())

    before = defaultdict(lambda: 0)
    for row in flows.filter(date__lt=start).values('Accounts_id', 'IO').annotate(total=Sum('amount')):
        before[row['Accounts_id']] += SIGN[row['IO']] * (row['total'] or 0)

    balance = 0
    for account in accounts:
        balance += before[account.id]
        started = account.Starting_balance_date
        if started and start.year > started.year:
            balance += account.Starting_balance or 0

    monthly = defaultdict(lambda: 0)
    for row in (flows.filter(date__year=year).annotate(m=ExtractMonth('date'))
                .values('m', 'IO').annotate(total=Sum('amount'))):
        monthly[row['m']] += SIGN[row['IO']] * (row['total'] or 0)

    out = []
    for m in range(1, 13):
        balance += monthly[m]
        for account in accounts:
            started = account.Starting_balance_date
            if started and started.year == year and started.month == m:
                balance += account.Starting_balance or 0
        out.append({SHORT[m - 1]: round(balance, 2)})
    return out


def daily_balance(scope, year, month_no):
    """Combined Chequing + Saving balance for each day of one month (for the monthly chart)."""
    from datetime import timedelta
    accounts = list(Accounts.objects.filter(**scope, account_type__in=['Chequing', 'Saving']))
    first = date(year, month_no, 1)
    last = (date(year + (month_no == 12), month_no % 12 + 1, 1)) - timedelta(days=1)
    flows = trans.objects.filter(**scope, Accounts_id__in=accounts, IO__in=SIGN.keys())

    balance = 0
    for row in flows.filter(date__lt=first).values('IO').annotate(total=Sum('amount')):
        balance += SIGN[row['IO']] * (row['total'] or 0)
    for account in accounts:
        balance += account.Starting_balance or 0

    per_day = defaultdict(lambda: 0)
    for row in flows.filter(date__range=(first, last)).values('date', 'IO').annotate(total=Sum('amount')):
        per_day[row['date']] += SIGN[row['IO']] * (row['total'] or 0)

    out, day = [], first
    while day <= last:
        balance += per_day[day]
        out.append({"label": day.strftime("%b/%d"), "y": round(balance, 2)})
        day += timedelta(days=1)
    return out
