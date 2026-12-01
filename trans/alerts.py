"""Flag unusual spending: new merchants, odd amounts and suspicious-looking names.

Levels:
  'warn' - worth a look: suspicious name, first purchase with a large or tiny
           amount, or far more than usual at a known merchant
  'new'  - first time buying from this merchant (normal amount)
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .autocat import RULE_CATEGORIES, merchant_key
from .models import trans

SUSPICIOUS = re.compile(
    r"crypto|bitcoin|\bbtc\b|coinbase|binance|kraken|shakepay|newton\.co|ndax|"
    r"gift ?cards?|giftcard|steam ?card|google ?play ?card|itunes ?card|"
    r"western ?union|moneygram|\bwire\b|remitly|worldremit|\bria\b|"
    r"casino|betting|\bbet365\b|poker|lotto|lottery|"
    r"forex|\bfx ?trade|paysafe|prepaid ?card|"
    r"\bverify\b|verification|\btest(ing)?\b|unknown merchant",
    re.I)

LARGE_NEW = 100      # first purchase at a merchant this big is worth a look
TINY = 2             # card-testing charges are usually under 2$
TIMES_USUAL = 3      # this many times the usual amount at a known merchant
MIN_JUMP = 50        # ...and at least this much more


class History:
    """Amounts previously spent per merchant."""

    def __init__(self, rows=()):
        self.amounts = defaultdict(list)
        for description, amount in rows:
            self.add(description, amount)

    def add(self, description, amount):
        key = merchant_key(description)
        if key:
            self.amounts[key].append(float(amount or 0))


def assess(description, amount, history, category_name=""):
    """Return (level, reason) for an expense; level '' means nothing unusual."""
    if category_name in RULE_CATEGORIES - {"unassigned"}:
        return "", ""
    amount = float(amount or 0)
    key = merchant_key(description)
    name = key.title() if key else "this merchant"
    seen = history.amounts.get(key, [])
    match = SUSPICIOUS.search(description or "")
    if match:
        return "warn", f"Suspicious-looking name ('{match.group(0)}')"
    if not seen:
        if amount < TINY:
            return "warn", f"Tiny charge from a new merchant ({name}). Card thieves often test cards this way"
        if amount >= LARGE_NEW:
            return "warn", f"First purchase at {name}, and it's {amount:,.2f}$"
        return "new", f"First time buying from {name}"
    usual = median(seen)
    if len(seen) >= 3 and amount >= usual * TIMES_USUAL and amount - usual >= MIN_JUMP:
        return "warn", f"{amount / usual:.0f}× the usual amount at {name} (usually about {usual:,.2f}$)"
    return "", ""


def scan_recent(user, days=30, today=None):
    """Check recent expenses against everything before them. Returns how many were flagged."""
    today = today or date.today()
    start = today - timedelta(days=days)
    rows = list(trans.objects.filter(user_id=user, IO='expense').select_related('category_id')
                .order_by('date', 'id'))
    history = History()
    flagged = 0
    for t in rows:
        if t.date >= start and not t.alert_cleared:
            level, reason = assess(t.description, t.amount, history,
                                   t.category_id.categories_name if t.category_id else "")
            if (level, reason[:255]) != (t.alert_level, t.alert_reason):
                t.alert_level, t.alert_reason = level, reason[:255]
                t.save(update_fields=['alert_level', 'alert_reason'])
            flagged += bool(level)
        history.add(t.description, t.amount)
    return flagged
