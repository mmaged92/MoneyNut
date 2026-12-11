"""Net worth: things you own (assets) and loans (debts), entered by hand.

Bank accounts and credit cards come from MoneyNut itself; these models hold
everything else (house, car, investments, gold, retirement plans, loans).
``family`` set = a household item, shown in the Family view and editable by
both people; empty = private to its owner.
"""
from django.contrib.auth.models import User
from django.db import models

from family.models import family

# How quickly an asset can become cash, most to least accessible.
TIERS = [
    ("liquid", "Liquid"),
    ("easy", "Easy to liquidate"),
    ("moderate", "Moderate to liquidate"),
    ("hard", "Hard to liquidate"),
    ("locked", "Locked"),
]
TIER_NOTES = {
    "liquid": "Cash, chequing, savings",
    "easy": "Stocks, ETFs, TFSA, gold",
    "moderate": "Car and similar",
    "hard": "House, property",
    "locked": "Work retirement plans",
}

KINDS = [
    ("cash", "Cash"),
    ("stocks", "Stocks"),
    ("etf", "ETFs"),
    ("tfsa", "TFSA"),
    ("gold", "Gold & jewellery"),
    ("house", "House"),
    ("property", "Other property"),
    ("car", "Car"),
    ("retirement", "Locked retirement (RRSP, DPSP…)"),
    ("other", "Other"),
]
DEFAULT_TIER = {"cash": "liquid", "stocks": "easy", "etf": "easy", "tfsa": "easy", "gold": "easy",
                "house": "hard", "property": "hard", "car": "moderate", "retirement": "locked", "other": "moderate"}

DEBT_KINDS = [("mortgage", "Mortgage"), ("car_loan", "Car loan"), ("loan", "Other loan")]
FREQUENCIES = [("monthly", "Monthly"), ("semi_monthly", "Twice a month"), ("biweekly", "Every 2 weeks"),
               ("weekly", "Weekly")]
RATE_TYPES = [("variable", "Variable"), ("fixed", "Fixed")]


class Asset(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    family = models.ForeignKey(family, on_delete=models.SET_NULL, null=True, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=KINDS, default="other")
    tier = models.CharField(max_length=10, choices=TIERS, default="moderate")
    # Values are kept in this currency (or in grams of gold) and shown in CAD at today's price.
    currency = models.CharField(max_length=3, default="CAD")
    unit = models.CharField(max_length=10, default="money")
    karat = models.PositiveSmallIntegerField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class AssetValue(models.Model):
    """One value at one date; the latest on or before a day is the value that day."""
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="values")
    date = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["-date", "-id"]


class Debt(models.Model):
    """A loan whose balance MoneyNut estimates: the balance on ``as_of``, plus
    monthly interest, minus payments it finds in the chosen category."""
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    family = models.ForeignKey(family, on_delete=models.SET_NULL, null=True, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=DEBT_KINDS, default="loan")
    balance = models.DecimalField(max_digits=14, decimal_places=2)
    as_of = models.DateField()
    annual_rate = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True)
    payment_category = models.CharField(max_length=120, blank=True, default="")
    # Loan terms (as on the bank's page). With a regular payment set, the balance
    # follows the payment schedule from ``as_of`` (the last payment date) instead
    # of the payments found in a category.
    payment = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    frequency = models.CharField(max_length=20, choices=FREQUENCIES, default="monthly")
    rate_type = models.CharField(max_length=10, choices=RATE_TYPES, default="variable")
    term_ends = models.DateField(null=True, blank=True)  # maturity / renewal date
    original_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def uses_terms(self):
        return bool(self.payment)


class AccountGroup(models.Model):
    """Override for how a MoneyNut account counts on the Net worth page
    (by default its name decides: TFSA → investment, RRSP/DPSP → locked…)."""
    account = models.OneToOneField("accounts.Accounts", on_delete=models.CASCADE, related_name="nw_group")
    kind = models.CharField(max_length=20, choices=KINDS, default="cash")
    tier = models.CharField(max_length=10, choices=TIERS, default="liquid")


CURRENCIES = [("CAD", "CAD $"), ("EGP", "EGP (Egyptian pound)"), ("USD", "USD $")]
UNITS = [("money", "Amount of money"), ("grams", "Grams of gold")]
KARATS = [(21, "21k"), (18, "18k"), (24, "24k")]


class Price(models.Model):
    """A public price in CAD on one day: 1 unit of a currency (EGP, USD) or
    1 gram of 24k gold (code GOLD_G). Fetched nightly from free services."""
    date = models.DateField()
    code = models.CharField(max_length=10)
    cad = models.DecimalField(max_digits=18, decimal_places=8)
    fetched = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["date", "code"], name="one_price_per_day")]
        ordering = ["-date"]
