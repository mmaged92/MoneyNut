from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from budgetapp.scope import family_for_request, get_scope

from . import calc
from . import prices
from .models import (CURRENCIES, DEBT_KINDS, DEFAULT_TIER, FREQUENCIES, KARATS, KINDS, RATE_TYPES, TIERS,
                     TIER_NOTES, UNITS, AccountGroup, Asset, AssetValue, Debt)

KIND_ICON = {"cash": "fa-money-bill-wave", "stocks": "fa-arrow-trend-up", "etf": "fa-chart-simple",
             "tfsa": "fa-piggy-bank", "gold": "fa-gem", "house": "fa-house", "property": "fa-building",
             "car": "fa-car", "retirement": "fa-lock", "other": "fa-box",
             "mortgage": "fa-house", "car_loan": "fa-car", "loan": "fa-hand-holding-dollar", "card": "fa-credit-card"}


def _money(text):
    try:
        return Decimal(str(text).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _day(text):
    try:
        return date.fromisoformat(text) if text else date.today()
    except ValueError:
        return date.today()


def _done(request, text, ok=True):
    request.session["nw_msg"] = {"text": text, "ok": ok}
    return redirect("net_worth")


@login_required
def net_worth(request):
    scope = get_scope(request)
    s = calc.summary(scope)
    top = max([a["value"] for a in s["assets"]] + [1])
    for a in s["assets"]:
        a["icon"] = KIND_ICON.get(a["kind"], "fa-box")
        a["bar"] = round(a["value"] * 100 / top, 1)
    top_d = max([d["value"] for d in s["debts"]] + [1])
    for d in s["debts"]:
        d["icon"] = KIND_ICON.get(d["kind"], "fa-hand-holding-dollar")
        d["bar"] = round(d["value"] * 100 / top_d, 1)
    tier_pct = {t["key"]: t["pct"] for t in s["tiers"]}
    return render(request, "networth/net_worth.html", {
        **s,
        "history": calc.history(scope),
        "tier_pct": tier_pct,
        "kinds": KINDS, "tiers_choices": TIERS, "debt_kinds": DEBT_KINDS, "frequencies": FREQUENCIES, "rate_types": RATE_TYPES, "default_tier": DEFAULT_TIER,
        "categories": sorted(scope.categories().values_list("categories_name", flat=True)),
        "my_assets": calc.assets_for(scope).order_by("name"),
        "my_debts": calc.debts_for(scope).order_by("name"),
        "my_accounts": [{"a": a, "group": calc.account_group(a)[2], "auto": calc.account_group(a)[:2]}
                        for a in _own_accounts(request.user)],
        "group_choices": calc.GROUP_CHOICES,
        "currencies": CURRENCIES, "units": UNITS, "karats": KARATS,
        "prices": _price_strip(),
        "msg": request.session.pop("nw_msg", None),
        "today": date.today(),
    })


@login_required
def asset_add(request):
    if request.method != "POST":
        return redirect("net_worth")
    name = (request.POST.get("name") or "").strip()
    kind = request.POST.get("kind") if request.POST.get("kind") in dict(KINDS) else "other"
    tier = request.POST.get("tier") if request.POST.get("tier") in dict(TIERS) else DEFAULT_TIER[kind]
    value = _money(request.POST.get("value"))
    if not name or value is None:
        return _done(request, "Give the item a name and a value.", ok=False)
    asset = Asset.objects.create(owner=request.user, family=family_for_request(request), name=name[:120],
                                 kind=kind, tier=tier, **_units(request))
    AssetValue.objects.create(asset=asset, date=_day(request.POST.get("date")), value=value)
    return _done(request, f"Added {asset.name}.")


@login_required
def asset_update(request, pk):
    asset = get_object_or_404(calc.editable_assets(request.user), pk=pk)
    if request.method != "POST":
        return redirect("net_worth")
    if request.POST.get("delete"):
        name = asset.name
        asset.delete()
        return _done(request, f"Removed {name}.")
    name = (request.POST.get("name") or "").strip()
    if name:
        asset.name = name[:120]
    if request.POST.get("kind") in dict(KINDS):
        asset.kind = request.POST["kind"]
    if request.POST.get("tier") in dict(TIERS):
        asset.tier = request.POST["tier"]
    if request.POST.get("unit"):
        for field, value in _units(request).items():
            setattr(asset, field, value)
    if request.POST.get("family_present"):
        asset.family = family_for_request(request)
    asset.save()
    value = _money(request.POST.get("value"))
    if value is not None and request.POST.get("value", "").strip():
        AssetValue.objects.create(asset=asset, date=_day(request.POST.get("date")), value=value)
    return _done(request, f"Saved {asset.name}.")


def _optional_day(text):
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _apply_terms(debt, post):
    """Loan terms from the form. "terms": follow the payment schedule;
    "category": lower the balance with payments found in a category."""
    if post.get("method") == "terms":
        debt.payment = _money(post.get("payment")) if (post.get("payment") or "").strip() else None
        debt.frequency = post.get("frequency") if post.get("frequency") in dict(FREQUENCIES) else "monthly"
        debt.rate_type = post.get("rate_type") if post.get("rate_type") in dict(RATE_TYPES) else "variable"
        debt.term_ends = _optional_day(post.get("term_ends"))
        debt.original_balance = _money(post.get("original")) if (post.get("original") or "").strip() else None
        debt.payment_category = ""
    elif post.get("method") == "category":
        debt.payment = None
        debt.payment_category = (post.get("category") or "")[:120]


@login_required
def debt_add(request):
    if request.method != "POST":
        return redirect("net_worth")
    name = (request.POST.get("name") or "").strip()
    balance = _money(request.POST.get("balance"))
    if not name or balance is None:
        return _done(request, "Give the debt a name and its balance.", ok=False)
    debt = Debt(owner=request.user, family=family_for_request(request), name=name[:120],
                kind=request.POST.get("kind") if request.POST.get("kind") in dict(DEBT_KINDS) else "loan",
                balance=balance, as_of=_day(request.POST.get("as_of")),
                annual_rate=_money(request.POST.get("rate")) if request.POST.get("rate") else None,
                payment_category=(request.POST.get("category") or "")[:120])
    _apply_terms(debt, request.POST)
    if request.POST.get("method") == "terms" and not debt.payment:
        return _done(request, "Enter the regular payment from your bank, or pick \"payments in a category\".", ok=False)
    debt.save()
    if debt.uses_terms:
        return _done(request, f"Added {name}. MoneyNut follows your payment schedule, like your bank does.")
    return _done(request, f"Added {name}. MoneyNut lowers it with each payment it finds.")


@login_required
def debt_update(request, pk):
    debt = get_object_or_404(calc.editable_debts(request.user), pk=pk)
    if request.method != "POST":
        return redirect("net_worth")
    if request.POST.get("delete"):
        name = debt.name
        debt.delete()
        return _done(request, f"Removed {name}.")
    name = (request.POST.get("name") or "").strip()
    if name:
        debt.name = name[:120]
    if request.POST.get("kind") in dict(DEBT_KINDS):
        debt.kind = request.POST["kind"]
    balance = _money(request.POST.get("balance"))
    if balance is not None and request.POST.get("balance", "").strip():
        # A new statement balance restarts the estimate from that date.
        debt.balance = balance
        debt.as_of = _day(request.POST.get("as_of"))
    if "rate" in request.POST:
        debt.annual_rate = _money(request.POST.get("rate")) if request.POST.get("rate") else None
    if request.POST.get("method"):
        _apply_terms(debt, request.POST)
    elif "category" in request.POST:
        debt.payment_category = (request.POST.get("category") or "")[:120]
    if request.POST.get("method") == "terms" and not debt.payment:
        return _done(request, "Enter the regular payment from your bank.", ok=False)
    if request.POST.get("family_present"):
        debt.family = family_for_request(request)
    debt.save()
    return _done(request, f"Saved {debt.name}.")


def _own_accounts(user):
    from accounts.models import Accounts
    from .calc import CARD_TYPES
    return (Accounts.objects.filter(user_id=user).exclude(account_type__in=CARD_TYPES)
            .select_related("nw_group").order_by("account_name"))


@login_required
def account_group(request, pk):
    """How one of your accounts counts on this page: cash, investment or locked."""
    account = get_object_or_404(_own_accounts(request.user), pk=pk)
    if request.method == "POST":
        choice = request.POST.get("group")
        if choice in calc.GROUP_TO_KIND:
            kind, tier = calc.GROUP_TO_KIND[choice]
            AccountGroup.objects.update_or_create(account=account, defaults={"kind": kind, "tier": tier})
        else:
            AccountGroup.objects.filter(account=account).delete()
        return _done(request, f"{account.account_name} updated.")
    return redirect("net_worth")


def _units(request):
    """currency / unit / karat from a form: money in CAD, EGP or USD, or grams of gold."""
    unit = "grams" if request.POST.get("unit") == "grams" else "money"
    if unit == "grams":
        try:
            karat = int(request.POST.get("karat") or 21)
        except ValueError:
            karat = 21
        return {"unit": "grams", "karat": karat if karat in dict(KARATS) else 21, "currency": "CAD"}
    currency = request.POST.get("currency") if request.POST.get("currency") in dict(CURRENCIES) else "CAD"
    return {"unit": "money", "karat": None, "currency": currency}


def _price_strip():
    book = prices.PriceBook()
    day, gold = book.latest(prices.GOLD)
    _, egp = book.latest("EGP")
    _, usd = book.latest("USD")
    if not day:
        return None
    return {"day": day, "egp_per_cad": round(1 / egp, 2) if egp else None, "usd": usd,
            "gold24": gold, "gold21": gold * 21 / 24 if gold else None, "gold18": gold * 18 / 24 if gold else None}


@login_required
def refresh_prices(request):
    if request.method == "POST":
        result = prices.update(force=True)
        return _done(request, "Prices " + result + ".", ok=not result.startswith("could not"))
    return redirect("net_worth")
