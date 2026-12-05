"""A demo login filled with realistic sample data, for showing MoneyNut to people.

Everything here is made up. The demo user is rebuilt from scratch every time
the add-on starts (dates always end "today"), so visitors can click around and
change things freely. The demo can't send email, invite people, share
accounts or change its own profile or password.
"""
import random
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.shortcuts import redirect

DEMO_EMAIL = "demo@moneynut.invalid"   # marks the account as the demo, so a real user is never touched
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December']

# Things a demo visitor must not do: anything that emails or invites real people, or locks others out.
BLOCKED_PREFIXES = ("/profile/", "/family/", "/accounts/share/", "/reset_password", "/admin/")


class DemoGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        demo = settings.DEMO_USERNAME
        if (demo and user is not None and user.is_authenticated and user.username == demo
                and request.method not in ("GET", "HEAD", "OPTIONS")
                and request.path_info.startswith(BLOCKED_PREFIXES)):
            if request.headers.get("Content-Type", "").startswith("application/json"):
                return JsonResponse({"error": "Not available in the demo"}, status=403)
            return redirect("/expense/dashboard/?demo_blocked=1")
        return self.get_response(request)


def _money(x):
    return Decimal(str(round(x, 2)))


def build(username, password, today=None, seed=7):
    """Create (or rebuild) the demo user with a few months of sample data. Returns the user."""
    from accounts.balance import refresh_balances
    from accounts.models import Accounts, Bank
    from budgetapp.views import create_default_categories
    from django.db.models import Q
    from saving import income_detect
    from saving.models import SavingGoal, SavingTarget
    from target.models import budget_target, categories_table
    from trans import alerts
    from trans.models import categorization, trans
    from trans.services import auto_categorize_unassigned
    from userprofile.models import UserProfile

    today = today or date.today()
    rnd = random.Random(seed)

    existing = User.objects.filter(username=username).first()
    if existing and existing.email != DEMO_EMAIL:
        raise ValueError(f"A real user called {username!r} already exists; pick another demo username")
    if existing:
        existing.delete()  # cascades to all of the demo's data
    user = User.objects.create_user(username=username, password=password, email=DEMO_EMAIL,
                                    first_name="Demo", last_name="User")
    UserProfile.objects.create(user_id=user, hide_setup_checklist=True)
    create_default_categories(user)
    cat = {c.categories_name: c for c in categories_table.objects.filter(user_id=user).select_related('main_category_id')}

    start = (today - relativedelta(months=4)).replace(day=1)
    bank = Bank.objects.create(Bank="Maple Bank", user_id=user)
    chequing = Accounts.objects.create(user_id=user, Bank=bank, account_type="Chequing", account_name="Everyday Chequing",
                                       account_number="4521", Starting_balance=Decimal("3200"), Starting_balance_date=start)
    savings = Accounts.objects.create(user_id=user, Bank=bank, account_type="Saving", account_name="High-Interest Savings",
                                      account_number="7788", Starting_balance=Decimal("8500"), Starting_balance_date=start)
    visa = Accounts.objects.create(user_id=user, Bank=bank, account_type="Credit", account_name="Rewards Visa",
                                   account_number="9012", Starting_balance=Decimal("0"), Starting_balance_date=start)

    rows = []

    def add(desc, when, amount, category, io="expense", account=chequing):
        if when > today:
            return
        c = cat[category]
        rows.append(trans(user_id=user, description=desc, date=when, amount=_money(amount), IO=io,
                          category_id=c, main_category_id=c.main_category_id, Accounts_id=account, category_source='manual'))

    # pay every 2 weeks, bills monthly
    payday = start + timedelta(days=4)
    while payday <= today:
        add("PAYROLL DEPOSIT NORTHWIND LTD", payday, 2480.00, "income", "income")
        payday += timedelta(days=14)
    month = start
    while month <= today:
        add("RENT - MAPLE PROPERTY MGMT", month, 1650, "housing")
        add("ENMAX ENERGY", month + timedelta(days=9), rnd.uniform(95, 140), "utilities")
        add("TELUS MOBILITY", month + timedelta(days=11), 65.00, "mobile bills")
        add("SHAW INTERNET", month + timedelta(days=15), 85.00, "internet")
        add("INTACT INSURANCE AUTO", month + timedelta(days=19), 145.00, "car insurance")
        add("NETFLIX.COM 866-579-7172 ON", month + timedelta(days=2), 18.99, "subscription", account=visa)
        add("SPOTIFY P1A2B3C", month + timedelta(days=7), 11.99, "subscription", account=visa)
        add("TRANSFER TO SAVINGS 7788", month + timedelta(days=5), 500, "transfer", "transfer-out")
        add("TRANSFER FROM CHEQUING 4521", month + timedelta(days=5), 500, "transfer", "transfer-in", account=savings)
        add("INTEREST PAID", month + relativedelta(months=1) - timedelta(days=1), rnd.uniform(14, 19), "income", "income", account=savings)
        add("PAYMENT - THANK YOU", month + timedelta(days=24), rnd.uniform(380, 620), "credit card payment", "credit card payment", account=visa)
        add("VISA PAYMENT REWARDS 9012", month + timedelta(days=24), rnd.uniform(380, 620), "credit card payment")
        month += relativedelta(months=1)

    # everyday spending
    day = start
    while day <= today:
        if day.weekday() == 5:
            store = rnd.choice(["SAFEWAY #4410 CALGARY AB", "REAL CDN SUPERSTORE #1508", "COSTCO WHOLESALE W539"])
            add(store, day, rnd.uniform(70, 210), "groceries", account=visa)
        if rnd.random() < 0.12:
            add(rnd.choice(["SHELL C04512 CALGARY", "PETRO-CANADA 98234", "CO-OP GAS BAR 211"]), day, rnd.uniform(48, 78), "gas", account=visa)
        if rnd.random() < 0.25:
            add(rnd.choice(["TIM HORTONS #2231", "STARBUCKS 4471 CALGARY", "UBER EATS *TRIP"]), day, rnd.uniform(4, 38), "food delivery", account=visa)
        if rnd.random() < 0.05:
            add(rnd.choice(["AMAZON.CA MKTP", "WINNERS #318", "CANADIAN TIRE #402"]), day, rnd.uniform(20, 95),
                rnd.choice(["miscellaneous", "clothes", "home improvement"]), account=visa)
        if rnd.random() < 0.03:
            add("CINEPLEX ODEON 9921", day, rnd.uniform(18, 45), "entertainment", account=visa)
        if rnd.random() < 0.03:
            add("SHOPPERS DRUG MART #2210", day, rnd.uniform(12, 60), "health", account=visa)
        day += timedelta(days=1)

    trans.objects.bulk_create(rows)

    # recent spending left uncategorised, so auto-categorising has something to show
    for when, desc, amount in ((1, "SAFEWAY #4410 CALGARY AB", 143.27), (2, "SHELL C09981 BANFF", 61.40),
                               (3, "TIM HORTONS #8812", 7.85), (4, "SHOPPERS DRUG MART #1188", 34.10),
                               (2, "COINBASE CANADA", 250.00), (1, "LITTLE ITALY BAKERY", 23.50),
                               (3, "AMAZON.CA MKTP", 482.99)):
        add(desc, today - timedelta(days=when), amount, "unassigned", account=visa)
    trans.objects.bulk_create(rows[-7:])

    categorization.objects.create(user_id=user, keyword="netflix", category_id=cat["subscription"])
    categorization.objects.create(user_id=user, keyword="tim hortons", category_id=cat["food delivery"])

    # monthly budgets for every month shown
    plan = {"housing": 1650, "utilities": 130, "mobile bills": 65, "internet": 85, "car insurance": 145,
            "groceries": 650, "gas": 220, "food delivery": 150, "subscription": 35, "entertainment": 60,
            "clothes": 80, "health": 50, "miscellaneous": 100, "home improvement": 60}
    for name in ("housing", "utilities", "mobile bills", "internet", "car insurance"):
        c = cat[name]
        c.Fixed_fees = True
        c.save(update_fields=["Fixed_fees"])
    month = start
    while month <= today + relativedelta(months=2):
        for name, amount in plan.items():
            budget_target.objects.create(user_id=user, frequency="monthly", category_id=cat[name], target=Decimal(amount),
                                         date=month, month=MONTHS[month.month - 1], year=str(month.year))
        SavingTarget.objects.create(user_id=user, frequency="monthly", Saving_target=Decimal("500"), date=month,
                                    month=MONTHS[month.month - 1], year=str(month.year))
        month += relativedelta(months=1)

    SavingGoal.objects.create(user_id=user, Goal_name="Emergency fund", Goal=Decimal("15000"), Account=savings,
                              create_date=start, due_date=today + relativedelta(months=10))
    SavingGoal.objects.create(user_id=user, Goal_name="Trip to Japan", Goal=Decimal("6000"), Account=savings,
                              create_date=start, due_date=today + relativedelta(months=6))

    for source in income_detect.detect(user, today):
        income_detect.add_to_expected(user, source["key"], today)
    _sample_net_worth(user, chequing, today)

    auto_categorize_unassigned(user)
    alerts.scan_recent(user, days=30, today=today)
    refresh_balances(Accounts.objects.filter(user_id=user, account_type__in=["Chequing", "Saving"]), Q(user_id=user))
    return user


def _sample_net_worth(user, chequing, today):
    """A car, a car loan and a TFSA, so the Net worth and Investments pages aren't empty."""
    try:
        from invest.models import Holding, HoldingValue, InvestAccount
        from networth.models import Asset, AssetValue, Debt
    except ImportError:
        return
    car = Asset.objects.create(owner=user, name="2019 Honda Civic", kind="car", tier="moderate")
    AssetValue.objects.create(asset=car, date=today, value=Decimal("18500"))
    Debt.objects.create(owner=user, name="Car loan", kind="car_loan", balance=Decimal("9800"), as_of=today,
                        annual_rate=Decimal("6.490"))
    tfsa = InvestAccount.objects.create(owner=user, name="TFSA", kind="tfsa")
    fund = Holding.objects.create(account=tfsa, name="All-in-one index ETF (sample)", units=Decimal("320"),
                                  auto=False, bought_on=today - relativedelta(months=14), cost=Decimal("9000"))
    HoldingValue.objects.create(holding=fund, date=today, value=Decimal("10480"), source=HoldingValue.MANUAL)
