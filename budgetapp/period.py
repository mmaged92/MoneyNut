"""Per-user selected reporting period.

The month and year a user is looking at live in their own session, so one
user's choice never changes what another user sees.
"""
from datetime import date

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']


def selected_period(request):
    """Return (year, month_name) chosen by this user, defaulting to today."""
    today = date.today()
    try:
        year = int(request.session.get("selected_year", today.year))
    except (TypeError, ValueError):
        year = today.year
    month = request.session.get("selected_month", MONTHS[today.month - 1])
    if month not in MONTHS:
        month = MONTHS[today.month - 1]
    return year, month
