"""Account balance calculation shared by personal and family dashboards."""
from datetime import date

from django.db.models import Q, Sum

from trans.models import trans

SIGN = {'income': 1, 'transfer-in': 1, 'transfer-out': -1, 'expense': -1}


def refresh_balances(accounts, scope):
    """Recalculate and save Balance for each account; return the total.

    Accounts without a starting date are skipped instead of breaking the
    dashboard. ``scope`` is a Q filter such as Q(user_id=user).
    One query per account instead of four per day since the start date.
    """
    total = 0
    today = date.today()
    for account in accounts:
        if not account.Starting_balance_date:
            continue
        balance = account.Starting_balance or 0
        rows = (trans.objects
                .filter(scope, Accounts_id=account, IO__in=SIGN.keys(),
                        date__range=(account.Starting_balance_date, today))
                .values('IO').annotate(total=Sum('amount')))
        for row in rows:
            balance += SIGN[row['IO']] * (row['total'] or 0)
        account.Balance = round(balance, 2)
        account.save(update_fields=['Balance'])
        total += balance
    return total
