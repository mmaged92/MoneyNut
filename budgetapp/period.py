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


def choose_month(request):
    """Read the month picker (dropdowns or ‹ › arrows), remember it, return (year, month_name)."""
    year, month = selected_period(request)
    if request.method == 'POST':
        try:
            year = int(request.POST.get('year') or year)
        except ValueError:
            pass
        if request.POST.get('month') in MONTHS:
            month = request.POST['month']
        shift = request.POST.get('shift')
        if shift in ('-1', '1'):
            index = year * 12 + MONTHS.index(month) + int(shift)
            year, month = index // 12, MONTHS[index % 12]
        request.session["selected_year"] = year
        request.session["selected_month"] = month
    return year, month


def choose_year(request):
    """Read the year picker (dropdown or ‹ › arrows), remember it, return the year."""
    year, _ = selected_period(request)
    if request.method == 'POST':
        try:
            year = int(request.POST.get('year') or year)
        except ValueError:
            pass
        if request.POST.get('shift') in ('-1', '1'):
            year += int(request.POST['shift'])
        request.session["selected_year"] = year
    return year
