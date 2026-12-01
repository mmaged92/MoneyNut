"""Email notifications: unusual charges, going over budget, bills due tomorrow.

Run every 15 minutes by the add-on's background loop (manage.py send_notifications).
Each kind of email is sent once: unusual charges are marked as emailed, the
over-budget email once per month, and the bills email once per day.
"""
from datetime import date, timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q

from expense import ha_sensors, insights
from trans.models import trans

from .models import NotificationEmail, UserProfile


def email_configured():
    return bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def recipients(user):
    return list(NotificationEmail.objects.filter(user_id=user).values_list('email', flat=True))


def _send(user, subject, lines):
    to = recipients(user)
    if not to or not email_configured():
        return False
    body = "\n".join(lines + ["", f"Open MoneyNut: {settings.SITE_URL}",
                              "Change these emails in MoneyNut under Settings → Notifications."])
    send_mail(f"MoneyNut: {subject}", body, settings.DEFAULT_FROM_EMAIL, to, fail_silently=False)
    return True


def unusual_digest(user, profile):
    if not profile.notify_unusual:
        return 0
    levels = ['warn', 'new'] if profile.notify_new_merchants else ['warn']
    qs = trans.objects.filter(user_id=user, alert_level__in=levels, alert_cleared=False, alert_emailed=False)
    items = list(qs.order_by('date'))
    if not items:
        return 0
    lines = [f"{len(items)} charge{'s' if len(items) != 1 else ''} to check:", ""]
    for t in items:
        mark = "⚠" if t.alert_level == 'warn' else "New"
        lines.append(f"{mark}  {t.date:%b %d}  {t.description}  {t.amount:,.2f}$")
        lines.append(f"      {t.alert_reason}")
    lines += ["", f"Review: {settings.SITE_URL}/trans/view/?unusual=1"]
    if _send(user, f"{len(items)} unusual charge{'s' if len(items) != 1 else ''}", lines):
        qs.filter(id__in=[t.id for t in items]).update(alert_emailed=True)
        return len(items)
    return 0


def over_budget(user, profile, today):
    month = today.strftime("%Y-%m")
    if not profile.notify_over_budget or profile.last_over_budget_month == month:
        return 0
    s = ha_sensors.summary(user, today)
    if s["budget_status"] != "Over budget":
        return 0
    lines = [f"You've spent {s['spent_this_month']:,.2f}$ this month, "
             f"{abs(s['budget_left']):,.2f}$ over your {s['budget_this_month']:,.2f}$ budget."]
    if _send(user, "over budget this month", lines):
        profile.last_over_budget_month = month
        profile.save(update_fields=['last_over_budget_month'])
        return 1
    return 0


def bills_tomorrow(user, profile, today):
    if not profile.notify_bills or profile.last_bills_notice == today:
        return 0
    tomorrow = today + timedelta(days=1)
    bills = [b for b in insights.upcoming_bills(user, days=1, today=today) if b["due"] == tomorrow]
    if not bills:
        return 0
    lines = ["Due tomorrow:"] + [f"  {b['merchant'].title()}: about {b['typical_amount']:,.2f}$ ({b['frequency']})" for b in bills]
    if _send(user, f"{len(bills)} bill{'s' if len(bills) != 1 else ''} due tomorrow", lines):
        profile.last_bills_notice = today
        profile.save(update_fields=['last_bills_notice'])
        return len(bills)
    return 0


def run_all(today=None):
    today = today or date.today()
    sent = 0
    for user_id in NotificationEmail.objects.values_list('user_id', flat=True).distinct():
        profile, _ = UserProfile.objects.get_or_create(user_id_id=user_id)
        user = profile.user_id
        sent += unusual_digest(user, profile)
        sent += over_budget(user, profile, today)
        sent += bills_tomorrow(user, profile, today)
    return sent


def send_test(user):
    return _send(user, "test email", ["This is a test. Email notifications from MoneyNut are working."])
