"""Publish a few MoneyNut numbers as Home Assistant sensors.

Runs inside the Home Assistant add-on, which gets a Supervisor token. Sensors
show up automatically (no YAML) and can drive dashboards and automations,
e.g. a phone notification when the month goes over budget.
"""
import json
import os
import urllib.request
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import User
from django.db.models import Count, Sum

from target.models import budget_target
from trans.models import trans

from . import insights

NOT_SPENDING = ['credit card payment', 'refund or cashback', 'transfer', 'income']


def pick_user(username=""):
    if username:
        return User.objects.filter(username=username).first()
    # Default: the account with the most transactions (the household's main user).
    return (User.objects.exclude(email="demo@moneynut.invalid")
            .annotate(n=Count('trans')).order_by('-n').first())


def summary(user, today=None):
    today = today or date.today()
    first = today.replace(day=1)
    last = first + relativedelta(months=1) - timedelta(days=1)
    spent = float(trans.objects.filter(user_id=user, IO='expense', date__range=(first, last))
                  .exclude(category_id__categories_name__in=NOT_SPENDING).aggregate(t=Sum('amount'))['t'] or 0)
    budget = float(budget_target.objects.filter(user_id=user, date__range=(first, last)).aggregate(t=Sum('target'))['t'] or 0)
    expected_so_far = budget * today.day / last.day
    if budget and spent > budget:
        status = "Over budget"
    elif budget and spent > expected_so_far * 1.1:
        status = "Spending fast"
    else:
        status = "On track"
    forecast = insights.month_forecast(user, today)
    bills = insights.upcoming_bills(user, days=7, today=today)
    upcoming = [b for b in bills if not b["overdue"]]
    nxt = upcoming[0] if upcoming else None
    return {
        "spent_this_month": round(spent, 2),
        "budget_this_month": round(budget, 2),
        "budget_left": round(budget - spent, 2),
        "budget_status": status,
        "balance": forecast["today"],
        "month_end_forecast": forecast["end_of_month"],
        "needs_review": trans.objects.filter(user_id=user, needs_review=True).count(),
        "next_bill": nxt,
        "bills_next_7_days": [{"merchant": b["merchant"].title(), "due": b["due"].isoformat(), "amount": b["typical_amount"]} for b in upcoming],
    }


def sensor_states(s):
    money = {"unit_of_measurement": "CAD", "device_class": "monetary", "state_class": "total"}
    nxt = s["next_bill"]
    return {
        "sensor.moneynut_spent_this_month": (s["spent_this_month"], {**money, "friendly_name": "MoneyNut spent this month",
                                              "budget": s["budget_this_month"], "budget_left": s["budget_left"], "icon": "mdi:cart"}),
        "sensor.moneynut_budget_status": (s["budget_status"], {"friendly_name": "MoneyNut budget status", "icon": "mdi:scale-balance"}),
        "sensor.moneynut_balance": (s["balance"], {**money, "friendly_name": "MoneyNut chequing + saving balance", "icon": "mdi:bank"}),
        "sensor.moneynut_month_end_forecast": (s["month_end_forecast"], {**money, "friendly_name": "MoneyNut month-end forecast", "icon": "mdi:crystal-ball"}),
        "sensor.moneynut_needs_review": (s["needs_review"], {"friendly_name": "MoneyNut transactions to review", "icon": "mdi:flag"}),
        "sensor.moneynut_next_bill": (
            nxt["merchant"].title() if nxt else "None this week",
            {"friendly_name": "MoneyNut next bill", "icon": "mdi:calendar-clock",
             "due": nxt["due"].isoformat() if nxt else None, "amount": nxt["typical_amount"] if nxt else None,
             "days_until_due": (nxt["due"] - date.today()).days if nxt else None,
             "bills_next_7_days": s["bills_next_7_days"]}),
    }


def push(states, token=None, base="http://supervisor/core/api"):
    token = token or os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("No SUPERVISOR_TOKEN: Home Assistant sensors only work inside the add-on")
    for entity_id, (state, attributes) in states.items():
        body = json.dumps({"state": state, "attributes": attributes}).encode()
        req = urllib.request.Request(f"{base}/states/{entity_id}", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    return len(states)
