"""Public prices in CAD, fetched once a day from free services (no account, no key).

- Exchange rates: open.er-api.com (CAD base) → CAD for 1 EGP, 1 USD, …
- Gold: api.gold-api.com (USD per troy ounce) → CAD per gram of 24k gold.

Only public prices are requested; nothing about the user is sent.
"""
import json
import logging
import urllib.request
from bisect import bisect_right
from datetime import date
from decimal import Decimal

from django.utils import timezone

from .models import Price

log = logging.getLogger(__name__)

RATES_URL = "https://open.er-api.com/v6/latest/CAD"
GOLD_URL = "https://api.gold-api.com/price/XAU"
CURRENCIES = ("EGP", "USD", "EUR", "GBP", "SAR", "AED")
GRAMS_PER_TROY_OUNCE = Decimal("31.1034768")
GOLD = "GOLD_G"


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "MoneyNut/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def update(force=False, today=None):
    """Fetch today's prices if missing (or ``force``). Returns a short status line."""
    today = today or timezone.localdate()
    if not force and Price.objects.filter(date=today, code=GOLD).exists() and Price.objects.filter(date=today, code="EGP").exists():
        return "prices already up to date"
    saved = []
    try:
        data = _get_json(RATES_URL)
        if data.get("result") != "success":
            raise ValueError(data.get("error-type") or "bad response")
        rates = data["rates"]
        for code in CURRENCIES:
            per_cad = Decimal(str(rates.get(code) or 0))
            if per_cad > 0:
                Price.objects.update_or_create(date=today, code=code, defaults={"cad": Decimal(1) / per_cad})
                saved.append(code)
    except Exception as e:  # keep yesterday's prices; try again next run
        log.warning("Exchange rates not updated: %s", e)
    try:
        usd_in_cad = Price.objects.filter(code="USD").order_by("-date").first()
        gold = _get_json(GOLD_URL)
        usd_per_oz = Decimal(str(gold["price"]))
        if usd_in_cad and usd_per_oz > 0:
            per_gram = usd_per_oz * usd_in_cad.cad / GRAMS_PER_TROY_OUNCE
            Price.objects.update_or_create(date=today, code=GOLD, defaults={"cad": per_gram})
            saved.append("gold")
    except Exception as e:
        log.warning("Gold price not updated: %s", e)
    return ("updated " + ", ".join(saved)) if saved else "could not reach the price services"


def due(now=None):
    """Nightly: after 9 PM if today's prices are missing, or any time if the latest are 2+ days old."""
    now = now or timezone.localtime()
    latest = Price.objects.filter(code=GOLD).order_by("-date").values_list("date", flat=True).first()
    if latest is None or (now.date() - latest).days >= 2:
        return True
    return now.hour >= 21 and latest < now.date()


class PriceBook:
    """All stored prices, loaded once: CAD value of a currency or gold on any day."""

    def __init__(self):
        self.series = {}
        for code, d, cad in Price.objects.order_by("date").values_list("code", "date", "cad"):
            dates, values = self.series.setdefault(code, ([], []))
            dates.append(d)
            values.append(float(cad))

    def cad(self, code, day):
        """CAD for 1 unit on ``day`` (the latest price on or before it; else the first one known)."""
        if code == "CAD":
            return 1.0
        if code not in self.series:
            return None
        dates, values = self.series[code]
        i = bisect_right(dates, day) - 1
        return values[max(i, 0)]

    def latest(self, code):
        if code not in self.series:
            return None, None
        dates, values = self.series[code]
        return dates[-1], values[-1]
