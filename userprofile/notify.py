"""Email notifications: unusual charges, going over budget, bills due tomorrow.

Run every 15 minutes by the add-on's background loop (manage.py send_notifications).
Each kind of email is sent once: unusual charges are marked as emailed, the
over-budget email once per month, and the bills email once per day.
"""
from datetime import date, timedelta
from email.mime.image import MIMEImage
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.db.models import Q

from expense import ha_sensors, insights
from trans.models import trans

from .models import NotificationEmail, UserProfile


# The header picture's sky for each month (as in static/css/months.css), shown until the picture loads.
SKIES = ["#A9C4D6", "#D9C3CE", "#C6D6D6", "#C9DBD3", "#BBDDE0", "#9ED2E4",
         "#FFCB47", "#F8D58F", "#CFE0D4", "#F0C39A", "#C9C3BB", "#8DB4C9"]


def email_configured():
    return bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def recipients(user):
    return list(NotificationEmail.objects.filter(user_id=user).values_list('email', flat=True))


def _send(user, subject, lines, **design):
    """Send to the user's notification addresses: a designed HTML email plus plain text.
    ``design``: title, intro, rows [{title, sub, amount, tag, tag_tone}], badge, tone,
    bar {budget, over} in percent, total, button_label, button_url."""
    to = recipients(user)
    if not to or not email_configured():
        return False
    site = settings.SITE_URL.rstrip("/")
    body = "\n".join(lines + ["", f"Open MoneyNut: {site}",
                              "Change these emails in MoneyNut under Settings → Notifications."])
    month = date.today().month
    ctx = {"subject": f"MoneyNut: {subject}", "site_url": site, "title": subject[:1].upper() + subject[1:],
           "preheader": lines[0] if lines else "", "button_url": site, "sky": SKIES[month - 1], **design}
    msg = EmailMultiAlternatives(f"MoneyNut: {subject}", body, settings.DEFAULT_FROM_EMAIL, to)
    msg.attach_alternative(render_to_string("emails/alert.html", ctx), "text/html")
    picture = MIMEImage((Path(settings.BASE_DIR) / "static" / "img" / "email" / f"{month:02d}.jpg").read_bytes(), "jpeg")
    picture.add_header("Content-ID", "<moneynut-month>")
    picture.add_header("Content-Disposition", "inline", filename="moneynut.jpg")
    msg.mixed_subtype = "related"  # the picture belongs inside the email, not in its attachment list
    msg.attach(picture)
    msg.send(fail_silently=False)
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
    rows = [{"title": t.description, "sub": f"{t.date:%b %d} · {t.alert_reason}", "amount": f"{t.amount:,.2f}$",
             "tag": "⚠" if t.alert_level == 'warn' else "New", "tag_tone": "warn" if t.alert_level == 'warn' else "info"}
            for t in items]
    n = len(items)
    if _send(user, f"{n} unusual charge{'s' if n != 1 else ''}", lines,
             title=f"{n} charge{'s' if n != 1 else ''} to check", badge="Unusual spending", tone="warn",
             intro="These charges look different from your usual spending. If they're fine, mark them as fine in MoneyNut.",
             rows=rows, button_label="Review charges",
             button_url=f"{settings.SITE_URL.rstrip('/')}/trans/view/?unusual=1"):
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
    over_pct = min(99, max(1, round(abs(s['budget_left']) * 100 / (s['spent_this_month'] or 1))))
    if _send(user, "over budget this month", lines, badge="Budget", tone="danger",
             title="You're over budget this month",
             intro=lines[0],
             bar={"budget": max(1, 100 - over_pct), "over": over_pct},
             rows=[{"title": "Spent this month", "amount": f"{s['spent_this_month']:,.2f}$"},
                   {"title": "Budget", "amount": f"{s['budget_this_month']:,.2f}$"},
                   {"title": "Over by", "amount": f"{abs(s['budget_left']):,.2f}$", "strong": True}],
             button_label="See the monthly report",
             button_url=f"{settings.SITE_URL.rstrip('/')}/expense/monthly_view"):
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
    total = sum(b['typical_amount'] for b in bills)
    if _send(user, f"{len(bills)} bill{'s' if len(bills) != 1 else ''} due tomorrow", lines,
             badge="Bills", tone="info", title=f"{len(bills)} bill{'s' if len(bills) != 1 else ''} due tomorrow",
             intro=f"Make sure there's money in the account for {tomorrow:%A, %B} {tomorrow.day}.",
             rows=[{"title": b['merchant'].title(), "sub": f"{b['frequency'].capitalize()} · {b.get('category') or ''}".rstrip(' ·'),
                    "amount": f"about {b['typical_amount']:,.2f}$"} for b in bills],
             total=f"Total about {total:,.2f}$" if len(bills) > 1 else "",
             button_label="See upcoming bills",
             button_url=f"{settings.SITE_URL.rstrip('/')}/expense/insights/"):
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
    return _send(user, "test email", ["This is a test. Email notifications from MoneyNut are working."],
                 badge="Test", title="Your MoneyNut emails are working",
                 intro="This is a test. Alerts for unusual charges, going over budget and bills due tomorrow will look like this.")
