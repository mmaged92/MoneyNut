"""Automatic categorisation of transactions.

How it decides, in order of trust:
1. Merchant memory - the same merchant (e.g. "tim hortons") has been put in
   one category before, consistently. Most reliable.
2. Recurring charges - same merchant, similar amount, regular spacing
   (weekly / every 2 weeks / monthly / yearly). Raises confidence.
3. Word model (naive Bayes) - for merchants never seen before, learns which
   words and amount sizes go with which category ("pharmacy" -> health).

Everything is learned from the user's own confirmed transactions. Every
automatic choice is flagged for review with a confidence score and a short
reason, and corrections feed straight back into the next run.
"""
import math
import re
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

# Words that say nothing about *what* was bought.
STOPWORDS = {
    "pos", "purchase", "debit", "credit", "visa", "mastercard", "mc", "interac", "payment",
    "to", "from", "by", "the", "of", "and", "for", "at", "on", "in", "ca", "can", "canada",
    "inc", "ltd", "llc", "corp", "co", "www", "com", "net", "org", "http", "https",
    "store", "shop", "online", "recurring", "preauthorized", "pre", "authorized", "pap",
    "bill", "pmt", "trx", "txn", "ref", "id", "no", "nbr", "card", "tap", "contactless",
    "auto", "withdrawal", "withdraw", "preauth",
    "ab", "bc", "sk", "mb", "qc", "ns", "nb", "pe", "nl", "yt", "nt", "nu", "usa", "us",
}

# Payment services: the real merchant is the word after them ("PAYPAL *OPENAI").
PROCESSORS = {"paypal", "pp", "sq", "sqr", "square", "stripe", "google", "apple", "applecom", "shopify", "paddle", "fs"}

# Money sent to or from people (e-transfers) depends on who and why, so never guess it.
PERSONAL_TRANSFER = re.compile(r"transfer|e-?trnsfr|etransfer", re.I)

# Categories decided by import rules (direction of money), never by the model.
RULE_CATEGORIES = {"credit card payment", "refund or cashback", "transfer", "income", "unassigned"}

AUTO_THRESHOLD = 0.55   # below this we leave it unassigned rather than guess
MIN_TRAINING_ROWS = 10


def tokens(description):
    text = (description or "").lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    out = []
    for tok in text.split():
        if any(ch.isdigit() for ch in tok):      # store numbers, card masks, dates, phone numbers
            continue
        if len(tok) < 2 or tok in STOPWORDS:
            continue
        out.append(tok)
    return out


def merchant_key(description):
    """Short merchant name used to group transactions.

    A distinctive first word is enough ('shell', 'safeway', 'netflix'), so the city
    that follows doesn't split one merchant into many. Short first words need the
    next word too ('tim hortons', 'home depot', 'uber eats').
    """
    toks = tokens(description)
    if not toks:
        return ""
    if toks[0] in PROCESSORS and len(toks) > 1:
        return f"{toks[0]} {toks[1]}"
    if len(toks[0]) >= 5 or len(toks) == 1:
        return toks[0]
    return " ".join(toks[:2])


def suggest_keyword(description):
    """A keyword that will match this description in the keyword rules (plain substring)."""
    raw = (description or "").lower()
    key = merchant_key(description)
    if key and key in raw:
        return key
    toks = tokens(description)
    return toks[0] if toks else (description or "").strip()[:40]


def amount_bucket(amount):
    try:
        value = abs(float(amount))
    except (TypeError, ValueError):
        return "amt:none"
    if value < 1:
        return "amt:0"
    return f"amt:{int(math.log2(value))}"


def features(description, amount):
    toks = tokens(description)
    feats = list(toks)
    feats += [f"{a}_{b}" for a, b in zip(toks, toks[1:])]   # word pairs: "tim_hortons"
    if toks:
        feats.append("first:" + toks[0])
    feats.append(amount_bucket(amount))
    return feats


# --------------------------------------------------------------------------- recurring

FREQUENCIES = (("weekly", 7, 2), ("every 2 weeks", 14, 1.5), ("twice a month", 15.2, 3),
               ("monthly", 30.4, 4), ("yearly", 365, 10))

# Words that describe *how* money arrived, not who sent it ("Direct deposit from ACME PAYROLL").
INCOME_NOISE = {"direct", "deposit", "deposits", "received", "receive", "transfer", "transfers", "sent",
                "etransfer", "autodeposit", "payroll", "pay", "mobile", "deposited", "credit", "memo",
                "dep", "dd", "pymt", "salary", "wages", "inc"}


def income_key(description):
    toks = [t for t in tokens(description) if t not in INCOME_NOISE]
    if not toks:
        return merchant_key(description)
    return toks[0] if len(toks[0]) >= 5 or len(toks) == 1 else " ".join(toks[:2])


def find_recurring(rows, key_fn=None):
    """rows: iterable of (description, date, amount, category_id).

    Returns {merchant_key: {...}} for charges that repeat on a regular schedule
    with a similar amount.
    """
    key_fn = key_fn or merchant_key
    by_key = defaultdict(list)
    for description, when, amount, category_id in rows:
        key = key_fn(description)
        if key and when:
            by_key[key].append((when, float(amount or 0), category_id))

    found = {}
    for key, items in by_key.items():
        if len(items) < 3:
            continue
        items.sort()
        amounts = [abs(a) for _, a, _ in items]
        typical = median(amounts)
        if typical <= 0:
            continue
        similar = [it for it in items if abs(abs(it[1]) - typical) <= max(0.15 * typical, 2)]
        if len(similar) < 3:
            continue
        dates = sorted({d for d, _, _ in similar})
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        if len(gaps) < 2:
            continue
        gap = median(gaps)
        for name, days, tolerance in FREQUENCIES:
            if abs(gap - days) <= tolerance:
                regular = sum(1 for g in gaps if abs(g - days) <= tolerance * 1.5) / len(gaps)
                if regular < 0.6:
                    continue  # try the next schedule (e.g. 15th + month-end looks like ~14 days)
                if True:
                    cats = Counter(c for _, _, c in similar if c)
                    found[key] = {
                        "merchant": key,
                        "days": sorted({d.day for d in dates[-6:]}),
                        "frequency": name,
                        "typical_amount": round(typical, 2),
                        "count": len(similar),
                        "last_date": dates[-1],
                        "next_date": dates[-1] + timedelta(days=round(days)),
                        "category_id": cats.most_common(1)[0][0] if cats else None,
                    }
                break
    return found


# --------------------------------------------------------------------------- model

class Categorizer:
    def __init__(self, alpha=0.5):
        self.alpha = alpha
        self.merchants = defaultdict(Counter)       # merchant -> Counter(category_id)
        self.feature_counts = defaultdict(Counter)   # category_id -> Counter(feature)
        self.feature_totals = Counter()
        self.class_counts = Counter()
        self.vocab = set()
        self.recurring = {}

    def fit(self, rows):
        """rows: iterable of (description, amount, category_id, date)."""
        rows = list(rows)
        for description, amount, category_id, _ in rows:
            if category_id is None:
                continue
            key = merchant_key(description)
            if key:
                self.merchants[key][category_id] += 1
            self.class_counts[category_id] += 1
            for f in features(description, amount):
                self.feature_counts[category_id][f] += 1
                self.feature_totals[category_id] += 1
                self.vocab.add(f)
        self.recurring = find_recurring((d, w, a, c) for d, a, c, w in rows)
        return self

    @property
    def trained(self):
        return sum(self.class_counts.values()) >= MIN_TRAINING_ROWS

    def _bayes(self, description, amount):
        probs = self._bayes_all(description, amount)
        best = max(probs, key=probs.get)
        return best, probs[best]

    def _bayes_all(self, description, amount):
        """{category_id: probability} for every category seen in training."""
        total = sum(self.class_counts.values())
        v = len(self.vocab) or 1
        feats = features(description, amount)
        scores = {}
        for cat, count in self.class_counts.items():
            score = math.log(count / total)
            denom = self.feature_totals[cat] + self.alpha * v
            for f in feats:
                score += math.log((self.feature_counts[cat][f] + self.alpha) / denom)
            scores[cat] = score
        top = max(scores.values())
        exp = {c: math.exp(s - top) for c, s in scores.items()}
        norm = sum(exp.values())
        return {c: e / norm for c, e in exp.items()}

    def suggestions(self, description, amount, names=None, k=3):
        """Up to ``k`` guesses [(category_id, confidence, reason)], best first,
        even when not sure enough to categorise automatically."""
        names = names or {}
        out = []
        if not self.trained or PERSONAL_TRANSFER.search(description or ""):
            return out
        key = merchant_key(description)
        seen = self.merchants.get(key)
        if seen:
            n = sum(seen.values())
            for cat, hits in seen.most_common(k):
                out.append((cat, round(hits / n * min(1.0, 0.7 + 0.1 * n), 2),
                            f"You put '{key}' in {names.get(cat, 'this category')} {hits} of {n} times"))
        words = [f for f in features(description, amount) if not f.startswith("amt:")]
        known = [f for f in words if f in self.vocab]
        if known:
            familiar = 0.6 + 0.4 * (len(known) / len(words))
            probs = self._bayes_all(description, amount)
            for cat, prob in sorted(probs.items(), key=lambda x: -x[1]):
                if len(out) >= k:
                    break
                if cat in [c for c, _, _ in out] or prob * familiar < 0.05:
                    continue
                out.append((cat, round(prob * familiar, 2),
                            f"Looks like your other {names.get(cat, '')} transactions".replace("  ", " ")))
        return out[:k]


    def predict(self, description, amount, names=None):
        """Return (category_id, confidence 0-1, reason) or (None, 0, reason)."""
        if not self.trained:
            return None, 0.0, "Not enough categorised transactions to learn from yet"
        if PERSONAL_TRANSFER.search(description or ""):
            return None, 0.0, "Transfers to people are left for you to categorise"
        names = names or {}
        key = merchant_key(description)
        seen = self.merchants.get(key)
        recurring = self.recurring.get(key)

        if seen:
            cat, hits = seen.most_common(1)[0]
            n = sum(seen.values())
            share = hits / n
            if n >= 2 and share >= 0.75:
                confidence = share * min(1.0, 0.7 + 0.1 * n)
                reason = f"'{key}' was put in {names.get(cat, 'this category')} {hits} of {n} times"
                if recurring:
                    confidence = min(1.0, confidence + 0.1)
                    reason += f"; recurring {recurring['frequency']} charge"
                return cat, round(confidence, 2), reason

        words = [f for f in features(description, amount) if not f.startswith("amt:")]
        known = [f for f in words if f in self.vocab]
        if not known:
            return None, 0.0, "Never seen anything like this merchant before"
        cat, prob = self._bayes(description, amount)
        # Less sure when only some of the words are familiar.
        prob *= 0.6 + 0.4 * (len(known) / len(words))
        reason = f"Looks like other {names.get(cat, '')} transactions".replace("  ", " ")
        if recurring and recurring.get("category_id") == cat:
            prob = min(1.0, prob + 0.1)
            reason += f"; recurring {recurring['frequency']} charge"
        return cat, round(prob, 2), reason


# Well-known merchants -> a usual category name, for merchants you haven't
# categorised yet. Only used if you have a category with that name.
MERCHANT_HINTS = [
    (r"uber\s*eats|doordash|skip\s*the\s*dishes|skipthedishes|tim hortons|starbucks|mcdonald|a&w|subway|"
     r"wendy|burger|pizza|domino|kfc|popeyes|chipotle|restaurant|cafe|coffee|sushi|shawarma", "food delivery"),
    (r"uber\s*\*?\s*trip|ubertrip|uber canada|lyft|transit|presto|parking|impark|indigo park|park\s*plus", "transportation"),
    (r"freshco|wal-?mart|costco|superstore|no frills|loblaws|sobeys|safeway|save-?on|t&t|food basics|"
     r"metro\b|wholesale|co-?op food|7[- ]?eleven|grocery|market|dollarama|real cdn", "groceries"),
    (r"shell|esso|petro[- ]?can|husky|chevron|gas bar|ultramar|pioneer|mobil\b|fas gas|centex", "gas"),
    (r"netflix|spotify|disney|apple\.com|google \*|youtube|prime video|amazon prime|crave|audible|"
     r"patreon|openai|chatgpt|icloud|microsoft", "subscription"),
    (r"fido|rogers|bell mobility|telus mobility|koodo|freedom mobile|virgin plus|public mobile|chatr|lucky mobile", "mobile bills"),
    (r"shaw|telus|bell canada|novus|teksavvy|internet", "internet"),
    (r"enmax|epcor|atco|direct energy|hydro|fortis|utilit", "utilities"),
    (r"cineplex|landmark cinema|steam|playstation|xbox|nintendo|ticketmaster|eventbrite", "entertainment"),
    (r"pharma|shoppers drug|rexall|london drugs|dental|clinic|physio|optom|medical", "health"),
    (r"winners|h&m|zara|old navy|gap\b|mark'?s|uniqlo|sport chek|nike|adidas|simons", "clothes"),
    (r"home depot|rona\b|lowe'?s|home hardware|ikea|canadian tire", "home improvement"),
    (r"salon|barber|spa\b|nail|sephora", "personal care"),
    (r"petsmart|pet valu|pet\b|vet\b|veterinar", "pet care"),
    (r"car wash|carwash", "car wash"),
    (r"goodlife|gym|fitness|ymca|yoga|climbing", "sport"),
    (r"donat|charity|red cross|unicef", "donations"),
]
_HINTS = [(re.compile(p, re.I), name) for p, name in MERCHANT_HINTS]


def hint_category(description):
    """Usual category name for a well-known merchant, or None."""
    for pattern, name in _HINTS:
        if pattern.search(description or ""):
            return name
    return None


def evaluate(rows, holdout=0.2):
    """Train on older transactions, test on the newest ones (like real use).

    rows: list of (description, amount, category_id, date). Returns a dict with
    how often the model would act (coverage) and how often it is right when it
    does (precision).
    """
    rows = sorted((r for r in rows if r[2] is not None), key=lambda r: r[3])
    if len(rows) < 25:
        return {"tested": 0}
    cut = int(len(rows) * (1 - holdout))
    model = Categorizer().fit(rows[:cut])
    test = rows[cut:]
    acted = right = right_any = 0
    for description, amount, category_id, _ in test:
        pred, conf, _ = model.predict(description, amount)
        right_any += pred == category_id
        if pred is not None and conf >= AUTO_THRESHOLD:
            acted += 1
            right += pred == category_id
    return {
        "tested": len(test),
        "coverage": round(acted / len(test), 3),
        "precision": round(right / acted, 3) if acted else None,
        "accuracy_if_always_guessing": round(right_any / len(test), 3),
    }
