"""Saving-goal maths shared by the personal and family views."""


def _balance(goal):
    account = goal.Account
    if account is None or account.Balance is None:
        return 0
    return account.Balance


def goal_summary(goal, today):
    """Return (current_balance, remaining, status) for a saving goal."""
    target = goal.Goal or 0
    balance = _balance(goal)
    remaining = max(target - balance, 0)

    if remaining == 0:
        status = "Goal Complete"
    elif not goal.due_date:
        status = ""
    elif today > goal.due_date:
        status = "Past Due"
    elif today == goal.due_date:
        status = "Not on Track"
    else:
        created = goal.create_date or today
        total_days = max((goal.due_date - created).days, 1)
        days_left = (goal.due_date - today).days
        # Behind schedule if the daily amount still needed is higher than the planned daily pace.
        status = "Not on Track" if remaining / days_left > target / total_days else "On Track"
    return balance, remaining, status


def goal_progress(goal):
    """Percentages for the progress chart."""
    target = goal.Goal or 0
    balance = _balance(goal)
    if target <= 0:
        saved_pct = 100
    else:
        saved_pct = min(max(balance * 100 / target, 0), 100)
    return [{'y': round(saved_pct, 2), 'label': 'Current balance'},
            {'y': round(100 - saved_pct, 2), 'label': 'Remaining'}]
