"""ETF and stock prices from a free public service (Yahoo Finance's chart feed:
no account, no key). Only ticker symbols are sent, nothing about the user.

Automatic holdings get today's price once a day, after 5 PM. Prices quoted in
another currency (USD…) are turned into CAD with Net worth's daily rates.
"""
import json
import logging
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone as dt_tz
from decimal import Decimal

from django.utils import timezone

from .models import Holding, HoldingValue

log = logging.getLogger(__name__)

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{query}"
UPDATE_HOUR = 17  # 5 PM


class PriceError(Exception):
    pass


def full_symbol(symbol, exchange):
    """XEQT + Toronto -> XEQT.TO; VOO + US -> VOO; anything + Other -> as typed."""
    s = (symbol or "").strip().upper().replace(" ", "")
    if not s:
        return ""
    if exchange in ("TO", "NE") and "." not in s:
        return f"{s}.{exchange}"
    return s


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (MoneyNut)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def _chart(symbol, **params):
    url = CHART_URL.format(symbol=urllib.parse.quote(symbol), query=urllib.parse.urlencode(params))
    try:
        data = _get_json(url)
    except Exception as e:
        raise PriceError(f"price service not reachable ({e.__class__.__name__})")
    result = ((data or {}).get("chart") or {}).get("result")
    if not result:
        raise PriceError(f"no prices found for {symbol}")
    return result[0]


SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search?{query}"
SEARCH_TYPES = {"ETF": "ETF", "EQUITY": "Stock", "MUTUALFUND": "Fund"}
_search_cache = {}


def split_symbol(symbol):
    """XEQT.TO -> (XEQT, TO); VOO -> (VOO, US); 7203.T -> (7203.T, RAW)."""
    if "." not in symbol:
        return symbol, "US"
    base, _, suffix = symbol.rpartition(".")
    if suffix in ("TO", "NE"):
        return base, suffix
    return symbol, "RAW"


def search(text):
    """ETFs, stocks and funds whose name or symbol matches ``text`` (best matches first)."""
    text = " ".join((text or "").split())[:60]
    if len(text) < 2:
        return []
    key = text.lower()
    if key in _search_cache:
        return _search_cache[key]
    query = urllib.parse.urlencode({"q": text, "quotesCount": 12, "newsCount": 0, "listsCount": 0,
                                    "region": "CA", "lang": "en-CA"})
    try:
        data = _get_json(SEARCH_URL.format(query=query))
    except Exception as e:
        raise PriceError(f"search not reachable ({e.__class__.__name__})")
    out = []
    for q in (data or {}).get("quotes") or []:
        kind = SEARCH_TYPES.get(q.get("quoteType"))
        symbol = q.get("symbol") or ""
        if not kind or not symbol:
            continue
        base, market = split_symbol(symbol)
        out.append({"symbol": symbol, "base": base, "market": market, "kind": kind,
                    "name": q.get("longname") or q.get("shortname") or symbol,
                    "exchange": q.get("exchDisp") or q.get("exchange") or ""})
    out.sort(key=lambda r: r["market"] == "RAW")  # keep the service's ranking; markets outside Canada/US last
    out = out[:8]
    if out:
        if len(_search_cache) > 500:
            _search_cache.clear()
        _search_cache[key] = out
    return out


def quote(symbol):
    """(price, currency, long name) right now."""
    r = _chart(symbol, range="5d", interval="1d")
    meta = r.get("meta") or {}
    price = meta.get("regularMarketPrice")
    if not price:
        raise PriceError(f"no price for {symbol}")
    name = meta.get("longName") or meta.get("shortName") or symbol
    return Decimal(str(price)), (meta.get("currency") or "CAD").upper()[:3], name


def history(symbol, start, end=None, interval="1d"):
    """[(date, close)] from ``start`` to ``end`` (today), and the currency."""
    end = end or date.today()
    p1 = int(datetime.combine(start, time(0), tzinfo=dt_tz.utc).timestamp())
    p2 = int(datetime.combine(end + timedelta(days=1), time(0), tzinfo=dt_tz.utc).timestamp())
    r = _chart(symbol, period1=p1, period2=p2, interval=interval)
    stamps = r.get("timestamp") or []
    closes = (((r.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
    gmt = int((r.get("meta") or {}).get("gmtoffset") or 0)
    out = []
    for ts, c in zip(stamps, closes):
        if c is not None:
            out.append((datetime.fromtimestamp(ts + gmt, tz=dt_tz.utc).date(), Decimal(str(c))))
    return out, ((r.get("meta") or {}).get("currency") or "CAD").upper()[:3]


def price_on(symbol, day):
    """Closing price on ``day`` (or the last trading day before it), and the currency."""
    rows, currency = history(symbol, day - timedelta(days=10), day)
    rows = [(d, c) for d, c in rows if d <= day]
    if not rows:
        raise PriceError(f"no price for {symbol} on {day:%b %d, %Y}")
    return rows[-1][1], currency


def fx(currency, day, book=None):
    """CAD for 1 unit of ``currency`` on ``day``."""
    if currency == "CAD":
        return Decimal(1)
    from networth import prices as nwp
    book = book or nwp.PriceBook()
    rate = book.cad(currency, day)
    if rate is None:
        nwp.update()  # first time: fetch today's exchange rates
        book = nwp.PriceBook()
        rate = book.cad(currency, day)
    if rate is None:
        raise PriceError(f"no {currency} → CAD exchange rate yet")
    return Decimal(str(rate))


def backfill(holding, book=None):
    """Weekly values from the day it was bought, so the chart shows the whole story."""
    if not holding.symbol or not holding.units or holding.bought_on >= date.today() - timedelta(days=7):
        return 0
    try:
        rows, currency = history(holding.symbol, holding.bought_on, interval="1wk")
    except PriceError as e:
        log.warning("History not loaded for %s: %s", holding.symbol, e)
        return 0
    n = 0
    today = date.today()
    for d, close in rows:
        if d < holding.bought_on or d >= today:
            continue
        value = holding.units * close * fx(currency, d, book)
        HoldingValue.objects.create(holding=holding, date=d, price=close, value=round(value, 2),
                                    source=HoldingValue.HISTORY)
        n += 1
    return n


def refresh(holding, today=None, book=None):
    """Store today's value of one automatic holding. Returns True on success."""
    today = today or timezone.localdate()
    try:
        price, currency, _ = quote(holding.symbol)
        value = (holding.units or 0) * price * fx(currency, today, book)
    except PriceError as e:
        holding.last_error = str(e)[:200]
        holding.save(update_fields=["last_error"])
        return False
    HoldingValue.objects.update_or_create(holding=holding, date=today, source=HoldingValue.AUTO,
                                          defaults={"price": price, "value": round(value, 2)})
    if holding.last_error or holding.currency != currency:
        holding.last_error, holding.currency = "", currency
        holding.save(update_fields=["last_error", "currency"])
    return True


def _waiting(today):
    done = HoldingValue.objects.filter(date=today, source=HoldingValue.AUTO).values("holding_id")
    return Holding.objects.filter(auto=True).exclude(symbol="").exclude(id__in=done)


def due(now=None):
    """Every day after 5 PM, while some automatic holding has no price for today."""
    now = now or timezone.localtime()
    return now.hour >= UPDATE_HOUR and _waiting(now.date()).exists()


def update_all(force=False, holdings=None, today=None):
    """Fetch today's price for automatic holdings. Returns a short status line."""
    today = today or timezone.localdate()
    if holdings is None:
        holdings = Holding.objects.filter(auto=True).exclude(symbol="") if force else _waiting(today)
    from networth import prices as nwp
    book = nwp.PriceBook()
    ok = failed = 0
    for h in holdings:
        if refresh(h, today, book):
            ok += 1
        else:
            failed += 1
    if not ok and not failed:
        return "nothing to update"
    return f"updated {ok}" + (f", {failed} failed" if failed else "")
