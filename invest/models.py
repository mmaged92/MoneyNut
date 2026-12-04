"""Investments: accounts (TFSA, RRSP…), the ETFs and stocks in them, and the
money moved into them.

A holding is updated automatically (daily price at 5 PM from a free service)
or by hand (you type its current value). Either way every value is kept, so
the gain over time can be shown.
"""
from django.contrib.auth.models import User
from django.db import models

from family.models import family

ACCOUNT_KINDS = [
    ("tfsa", "TFSA"),
    ("gtfsa", "Group TFSA"),
    ("fhsa", "FHSA"),
    ("resp", "RESP"),
    ("nonreg", "Non-registered"),
    ("rrsp", "RRSP"),
    ("grsp", "Group RRSP"),
    ("rpp", "RPP (registered pension plan)"),
    ("dpsp", "DPSP"),
    ("dcpp", "DCPP / pension plan"),
    ("other", "Other"),
]
# Retirement money: locked on Net worth, left out of spending reports, and shown
# on its own page (Retirement accounts). Everything else is under ETFs & stocks.
LOCKED_KINDS = {"rrsp", "grsp", "rpp", "dpsp", "dcpp"}
# Each type has a tab on the Investments page.
SECTIONS = {"tfsa": "TFSA", "rrsp": "RRSP", "rpp": "RPP", "dpsp": "DPSP", "non-registered": "Non-registered"}
SECTION_KINDS = {
    "tfsa": {"tfsa", "gtfsa"},
    "rrsp": {"rrsp", "grsp"},
    "rpp": {"rpp", "dcpp"},
    "dpsp": {"dpsp"},
    "non-registered": {"nonreg", "fhsa", "resp", "other"},
}


def section_of(kind):
    return next((s for s, kinds in SECTION_KINDS.items() if kind in kinds), "non-registered")
# Work plans (Sun Life, Canada Life…): funds usually have no public price, so
# new funds in them start as "I'll update it myself".
WORK_PLAN_KINDS = {"grsp", "rpp", "dpsp", "dcpp"}
EXCHANGES = [("TO", "Toronto (TSX)"), ("US", "US (NYSE, Nasdaq)"), ("NE", "Cboe Canada (NEO)"), ("RAW", "Other (full symbol)")]


class InvestAccount(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    family = models.ForeignKey(family, on_delete=models.SET_NULL, null=True, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=ACCOUNT_KINDS, default="tfsa")
    # The same account in MoneyNut (bank statements), if any: Net worth then
    # uses the investment value instead of that account's cash balance.
    linked_account = models.OneToOneField("accounts.Accounts", on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name="invest_account")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def locked(self):
        return self.kind in LOCKED_KINDS

    @property
    def section(self):
        return section_of(self.kind)


class Holding(models.Model):
    account = models.ForeignKey(InvestAccount, on_delete=models.CASCADE, related_name="holdings")
    symbol = models.CharField(max_length=24, blank=True, default="")  # as sent to the price service, e.g. XEQT.TO
    name = models.CharField(max_length=120)
    units = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    currency = models.CharField(max_length=3, default="CAD")  # currency the price is quoted in
    auto = models.BooleanField(default=True)  # False: you enter the value yourself
    bought_on = models.DateField()
    cost = models.DecimalField(max_digits=14, decimal_places=2)  # what you paid, in CAD
    last_error = models.CharField(max_length=200, blank=True, default="")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class HoldingValue(models.Model):
    """Value in CAD on one day (the latest on or before a day is the value that day)."""
    AUTO, MANUAL, HISTORY = "auto", "manual", "history"
    holding = models.ForeignKey(Holding, on_delete=models.CASCADE, related_name="values")
    date = models.DateField()
    price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)  # per unit, in its currency
    value = models.DecimalField(max_digits=14, decimal_places=2)
    source = models.CharField(max_length=10, default=AUTO)

    class Meta:
        ordering = ["date", "id"]


class Contribution(models.Model):
    """Money moved into an investment account: a transaction you marked as
    investment money, or an amount typed by hand."""
    account = models.ForeignKey(InvestAccount, on_delete=models.CASCADE, related_name="contributions")
    trans = models.OneToOneField("trans.trans", on_delete=models.CASCADE, null=True, blank=True,
                                 related_name="invest_contribution")
    date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True, default="")
    # A transaction marked as investment money stops counting as spending; this
    # keeps what it was so un-marking puts it back.
    original_io = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        ordering = ["-date", "-id"]
