"""Find recurring income (pay, regular transfers in) in uploaded statements and turn it into expected income."""
import calendar
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from family.models import familyMemebers
from trans.autocat import find_recurring, income_key
from trans.models import trans

from .models import expectedIncome

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December']
FREQ_CODE = {"weekly": "weekly", "every 2 weeks": "bi-weekly", "twice a month": "semi-monthly",
             "monthly": "monthly", "yearly": "annually"}
STEP = {"weekly": 7, "every 2 weeks": 14, "monthly": 30.44, "yearly": 365}


def _future_dates(item, today, months=12):
    """Expected pay dates from tomorrow until ``months`` ahead."""
    end = today + relativedelta(months=months)
    last = item["last_date"]
    out = []
    if item["frequency"] == "twice a month":
        # e.g. the 15th and the last day of the month
        days = item["days"]
        early = min(days)
        late_is_month_end = max(days) >= 28
        late = max(days)
        cursor = date(today.year, today.month, 1)
        while cursor <= end:
            last_day = calendar.monthrange(cursor.year, cursor.month)[1]
            for d in (early, last_day if late_is_month_end else min(late, last_day)):
                when = cursor.replace(day=min(d, last_day))
                if today < when <= end:
                    out.append(when)
            cursor += relativedelta(months=1)
        return out
    if item["frequency"] == "monthly":
        n = 1
        while True:
            when = last + relativedelta(months=n)
            if when > end:
                return out
            if when > today:
                out.append(when)
            n += 1
    step = STEP[item["frequency"]]
    n = 1
    while True:
        when = last + timedelta(days=round(step * n))
        if when > end:
            return out
        if when > today:
            out.append(when)
        n += 1


def detect(user, today=None):
    """Recurring income sources still active, with their expected future dates.
    ``user`` may be a Personal/Family scope (Family: income into joint accounts)."""
    from budgetapp.scope import as_scope
    scope = as_scope(user)
    user = scope.user
    today = today or date.today()
    rows = (scope.transactions().filter(IO__in=['income', 'transfer-in'])
            .values_list('description', 'date', 'amount', 'category_id'))
    sources = []
    for key, item in find_recurring(rows, key_fn=income_key).items():
        period = {"weekly": 7, "every 2 weeks": 14, "twice a month": 15.2, "monthly": 30.4, "yearly": 365}[item["frequency"]]
        if (today - item["last_date"]).days > period * 1.5 + 5:
            continue  # stopped
        dates = _future_dates(item, today)
        if not dates:
            continue
        added = expectedIncome.objects.filter(scope.sq, date__in=dates).count()
        sources.append({**item, "key": key, "name": key.title(), "next_dates": dates,
                        "frequency_code": FREQ_CODE[item["frequency"]], "already_added": added >= len(dates)})
    return sorted(sources, key=lambda s: -s["typical_amount"])


def add_to_expected(user, key, today=None, family=None):
    """Create expected-income entries for one detected source. Returns how many were added.
    ``family``: the household for Family income, or None for personal."""
    from budgetapp.scope import as_scope
    scope = as_scope(user)
    user = scope.user
    source = next((s for s in detect(scope, today) if s["key"] == key), None)
    if source is None:
        return 0
    added = 0
    for when in source["next_dates"]:
        same = expectedIncome.objects.filter(user_id=user, date=when, Expected_income=source["typical_amount"])
        if same.exists():
            if family:  # already in Personal: show it in Family too
                added += same.filter(family_id=None).update(family_id=family)
            continue
        expectedIncome.objects.create(user_id=user, family_id=family,
                                      frequency=source["frequency_code"], date=when,
                                      month=MONTHS[when.month - 1], year=str(when.year),
                                      Expected_income=source["typical_amount"])
        added += 1
    return added
