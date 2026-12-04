import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from budgetapp.scope import editable_transactions, family_for_request, get_scope

from . import calc, prices
from .models import (ACCOUNT_KINDS, EXCHANGES, LOCKED_KINDS, SECTION_KINDS, SECTIONS, WORK_PLAN_KINDS, Contribution,
                     Holding, HoldingValue, InvestAccount, section_of)

# What each tab says.
INFO = {
    "tfsa": {"sub": "TFSA and group TFSA", "placeholder": "e.g. TFSA – Wealthsimple", "add": "ETF or stock"},
    "rrsp": {"sub": "RRSP and group RRSP", "placeholder": "e.g. RRSP – Wealthsimple, Group RRSP – Sun Life",
             "add": "Fund, ETF or stock"},
    "rpp": {"sub": "Registered pension plans (RPP, DCPP)", "placeholder": "e.g. Sun Life RPP", "add": "Fund"},
    "dpsp": {"sub": "Deferred profit sharing plans", "placeholder": "e.g. Sun Life DPSP", "add": "Fund"},
    "non-registered": {"sub": "Non-registered accounts, and FHSA and RESP", "placeholder": "e.g. Questrade cash account",
                       "add": "ETF or stock"},
}


def section_url(section):
    from django.urls import reverse
    return reverse("investments") if section == "tfsa" else reverse("investments_section", args=[section])

LIKELY = re.compile(r"(wealthsimple|questrade|qtrade|tfsa|rrsp|fhsa|resp|invest|brokerage|etf|stock|"
                    r"disnat|itrade|direct\s*invest|ws\s|td\s*easy|rbc\s*di|bmo\s*il)", re.I)


def _money(text):
    try:
        v = Decimal(str(text).replace(",", "").replace("$", "").strip())
        return v if v >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def _day(text, default=None):
    try:
        d = date.fromisoformat(text) if text else (default or date.today())
    except ValueError:
        d = default or date.today()
    return min(d, date.today())


def _done(request, text, ok=True, section=None):
    """Back to the tab the form was on (or the tab the account now belongs to)."""
    request.session["inv_msg"] = {"text": text, "ok": ok}
    section = section or request.POST.get("section")
    return redirect(section_url(section if section in SECTIONS else "tfsa"))


def _linkable_accounts(user, current=None):
    """Your MoneyNut accounts (not cards) that aren't linked to another investment account yet."""
    from accounts.models import Accounts
    from networth.calc import CARD_TYPES
    qs = Accounts.objects.filter(user_id=user).exclude(account_type__in=CARD_TYPES)
    taken = InvestAccount.objects.exclude(linked_account=None)
    if current:
        taken = taken.exclude(pk=current.pk)
    return qs.exclude(id__in=taken.values("linked_account_id")).order_by("account_name")


def _candidates(user, query=""):
    """Money that left your accounts and might have gone to investments."""
    since = date.today() - timedelta(days=365)
    linked = InvestAccount.objects.exclude(linked_account=None).values("linked_account_id")
    qs = (editable_transactions(user).filter(IO__in=["transfer-out", "expense"], date__gte=since, amount__gt=0)
          .filter(invest_contribution__isnull=True).exclude(Accounts_id__in=linked)
          .select_related("Accounts_id").order_by("-date", "-id"))
    if query:
        return list(qs.filter(description__icontains=query)[:40])
    rows = list(qs[:400])
    likely = [t for t in rows if LIKELY.search(t.description or "") or LIKELY.search(t.notes or "")]
    return likely[:25]


@login_required
def investments(request, section="tfsa"):
    if section not in SECTIONS:
        from django.http import Http404
        raise Http404
    scope = get_scope(request)
    s = calc.summary(scope, section=section)
    my_accounts = list(calc.in_section(calc.editable_accounts(request.user), section))
    query = (request.GET.get("q") or "").strip()[:60]
    return render(request, "invest/investments.html", {
        **s,
        "section": section, "section_title": SECTIONS[section], "info": INFO[section],
        "tabs": [{"key": k, "title": t, "url": section_url(k)} for k, t in SECTIONS.items()],
        "chart": calc.chart(scope, section=section),
        "kinds": ACCOUNT_KINDS, "exchanges": EXCHANGES,
        "section_kinds": [(k, label) for k, label in ACCOUNT_KINDS if k in SECTION_KINDS[section]],
        "my_accounts": my_accounts,
        "linkable": _linkable_accounts(request.user),
        "candidates": _candidates(request.user, query) if my_accounts else [],
        "work_kinds": WORK_PLAN_KINDS,
        "query": query,
        "msg": request.session.pop("inv_msg", None),
        "today": date.today(),
        "update_hour": prices.UPDATE_HOUR,
    })


# ---------- accounts

@login_required
def account_add(request):
    if request.method != "POST":
        return redirect("investments")
    name = (request.POST.get("name") or "").strip()
    if not name:
        return _done(request, "Give the account a name.", ok=False)
    kind = request.POST.get("kind") if request.POST.get("kind") in dict(ACCOUNT_KINDS) else "other"
    if kind not in LOCKED_KINDS and re.search(r"\bRPP\b", name, re.I):
        kind = "rpp"  # a registered pension plan belongs with the other work plans
    link = None
    if request.POST.get("linked"):
        link = _linkable_accounts(request.user).filter(id=request.POST["linked"]).first()
    acc = InvestAccount.objects.create(owner=request.user, family=family_for_request(request), name=name[:120],
                                       kind=kind, linked_account=link)
    what = "the funds" if acc.kind in WORK_PLAN_KINDS else "the ETFs or stocks"
    return _done(request, f"Added {name}. Now add {what} in it.", section=acc.section)


@login_required
def account_update(request, pk):
    acc = get_object_or_404(calc.editable_accounts(request.user), pk=pk)
    if request.method != "POST":
        return redirect("investments")
    if request.POST.get("delete"):
        with transaction.atomic():
            for c in acc.contributions.exclude(trans=None):
                _restore(c)
            acc.delete()
        return _done(request, f"Removed {acc.name}.")
    name = (request.POST.get("name") or "").strip()
    if name:
        acc.name = name[:120]
    if request.POST.get("kind") in dict(ACCOUNT_KINDS):
        acc.kind = request.POST["kind"]
    if "linked" in request.POST:
        acc.linked_account = (_linkable_accounts(request.user, acc).filter(id=request.POST["linked"]).first()
                              if request.POST["linked"] else None)
    if request.POST.get("family_present"):
        acc.family = family_for_request(request)
    acc.save()
    moved = acc.section != request.POST.get("section", acc.section)
    return _done(request, f"Saved {acc.name}." + (f" It's now under {SECTIONS[acc.section]}." if moved else ""),
                 section=acc.section)


# ---------- holdings

@login_required
def holding_add(request):
    if request.method != "POST":
        return redirect("investments")
    acc = get_object_or_404(calc.editable_accounts(request.user), pk=request.POST.get("account") or 0)
    auto = request.POST.get("mode") != "manual"
    start = "bought" if request.POST.get("start") == "bought" else "value"
    units = _money(request.POST.get("units")) if request.POST.get("units") else None
    paid = _money(request.POST.get("paid")) if request.POST.get("paid") else None
    current = _money(request.POST.get("value")) if request.POST.get("value") else None
    bought_on = _day(request.POST.get("bought_on")) if start == "bought" else date.today()
    name = (request.POST.get("name") or "").strip()[:120]
    symbol = prices.full_symbol(request.POST.get("symbol"), request.POST.get("exchange") or "TO")
    today = date.today()

    if auto:
        if not symbol:
            return _done(request, "Type the ETF or stock symbol (like XEQT or VFV).", ok=False)
        try:
            price_now, currency, long_name = prices.quote(symbol)
            rate_now = prices.fx(currency, today)
            if start == "bought":
                if not units:
                    return _done(request, "Type how many units you bought.", ok=False)
                then, _ = prices.price_on(symbol, bought_on)
                cost = paid if paid is not None else units * then * prices.fx(currency, bought_on)
            else:
                if not units and not current:
                    return _done(request, "Type how many units you have, or what they're worth today.", ok=False)
                if not units:
                    units = current / (price_now * rate_now)
                cost = paid if paid is not None else units * price_now * rate_now
        except prices.PriceError as e:
            return _done(request, f"Couldn't get the price of {symbol}: {e}. Check the symbol and market, "
                                  "or switch to 'I'll update it myself'.", ok=False)
        with transaction.atomic():
            h = Holding.objects.create(account=acc, symbol=symbol, name=name or long_name[:120], units=units,
                                       currency=currency, auto=True, bought_on=bought_on, cost=round(cost, 2))
            HoldingValue.objects.create(holding=h, date=bought_on, price=None, value=h.cost,
                                        source=HoldingValue.HISTORY)
            HoldingValue.objects.create(holding=h, date=today, price=price_now,
                                        value=round(units * price_now * rate_now, 2), source=HoldingValue.AUTO)
        if start == "bought":
            prices.backfill(h)
        return _done(request, f"Added {h.name}: worth {h.values.last().value:,.2f}$ today. "
                              f"The price updates every day at {prices.UPDATE_HOUR - 12} PM.")

    # Updated by hand
    if not name and not symbol:
        return _done(request, "Give it a name (or a symbol).", ok=False)
    if start == "bought":
        if paid is None:
            return _done(request, "Type what you paid.", ok=False)
        cost = paid
        current = current if current is not None else paid
    else:
        if current is None:
            return _done(request, "Type what it's worth today.", ok=False)
        cost = paid if paid is not None else current
    with transaction.atomic():
        h = Holding.objects.create(account=acc, symbol=symbol if request.POST.get("symbol") else "",
                                   name=name or symbol, units=units, auto=False, bought_on=bought_on,
                                   cost=round(cost, 2))
        if bought_on < today:
            HoldingValue.objects.create(holding=h, date=bought_on, value=h.cost, source=HoldingValue.MANUAL)
        HoldingValue.objects.create(holding=h, date=today, value=round(current, 2), source=HoldingValue.MANUAL)
    return _done(request, f"Added {h.name}. Update its value whenever you like.")


@login_required
def holding_update(request, pk):
    h = get_object_or_404(calc.editable_holdings(request.user), pk=pk)
    if request.method != "POST":
        return redirect("investments")
    if request.POST.get("delete"):
        h.delete()
        return _done(request, f"Removed {h.name}.")
    name = (request.POST.get("name") or "").strip()
    if name:
        h.name = name[:120]
    if request.POST.get("units", "").strip():
        units = _money(request.POST["units"])
        if units:
            h.units = units
    if request.POST.get("cost", "").strip():
        cost = _money(request.POST["cost"])
        if cost is not None:
            h.cost = cost
    want_auto = request.POST.get("mode") == "auto"
    if want_auto and not (h.symbol and h.units):
        h.save()
        return _done(request, f"To update {h.name} automatically it needs a symbol and the number of units.", ok=False)
    turned_on = want_auto and not h.auto
    if "mode" in request.POST:
        h.auto = want_auto
    h.save()
    value = _money(request.POST.get("value")) if request.POST.get("value", "").strip() else None
    if value is not None:
        HoldingValue.objects.create(holding=h, date=_day(request.POST.get("date")), value=value,
                                    source=HoldingValue.MANUAL)
    if turned_on:
        prices.refresh(h)
    return _done(request, f"Saved {h.name}.")


@login_required
def search(request):
    """Find an ETF or stock by name or symbol (for the add form)."""
    try:
        results = prices.search(request.GET.get("q"))
    except prices.PriceError as e:
        return JsonResponse({"results": [], "error": str(e)})
    return JsonResponse({"results": results})


@login_required
def refresh(request):
    if request.method == "POST":
        mine = calc.editable_holdings(request.user).filter(auto=True).exclude(symbol="")
        result = prices.update_all(holdings=mine)
        return _done(request, "Prices: " + result + ".", ok="failed" not in result)
    return redirect("investments")


# ---------- money moved into investments

def _restore(c):
    """Un-mark: the transaction counts as it did before."""
    t = c.trans
    if t is not None and c.original_io and t.IO != c.original_io:
        t.IO = c.original_io
        t.save(update_fields=["IO"])


@login_required
def mark(request):
    """Mark a transaction as money moved into an investment account."""
    if request.method != "POST":
        return redirect("investments")
    acc = get_object_or_404(calc.editable_accounts(request.user), pk=request.POST.get("account") or 0)
    t = get_object_or_404(editable_transactions(request.user).filter(invest_contribution__isnull=True),
                          pk=request.POST.get("trans") or 0)
    with transaction.atomic():
        Contribution.objects.create(account=acc, trans=t, date=t.date, amount=abs(t.amount),
                                    note=t.description[:200], original_io=t.IO)
        if t.IO == "expense":  # investing isn't spending
            t.IO = "transfer-out"
            t.save(update_fields=["IO"])
    return _done(request, f"{abs(t.amount):,.2f}$ from {t.date:%b %d} is now money in {acc.name}.")


@login_required
def contribution_add(request):
    if request.method != "POST":
        return redirect("investments")
    acc = get_object_or_404(calc.editable_accounts(request.user), pk=request.POST.get("account") or 0)
    amount = _money(request.POST.get("amount"))
    if not amount:
        return _done(request, "Type the amount you moved.", ok=False)
    Contribution.objects.create(account=acc, date=_day(request.POST.get("date")), amount=amount,
                                note=(request.POST.get("note") or "").strip()[:200])
    return _done(request, f"Added {amount:,.2f}$ to {acc.name}.")


@login_required
def contribution_delete(request, pk):
    c = get_object_or_404(Contribution.objects.filter(account__in=calc.editable_accounts(request.user)), pk=pk)
    if request.method == "POST":
        with transaction.atomic():
            _restore(c)
            c.delete()
        return _done(request, "Removed. That money counts like before.")
    return redirect("investments")
