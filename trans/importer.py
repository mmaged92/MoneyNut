"""Bank statement import: read a file, work out which account it belongs to,
and save its transactions.

Used by the drop-or-upload screen (several files, confirm first) and by the
older one-file form. Nothing here talks to outside services.
"""
import csv
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction as db_transaction

from target.models import categories_table, main_category
from . import alerts
from .models import FileMapping, UploadRule, categorization, trans
from .services import apply_prediction, build_model

DATE_FORMATS = ["%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%Y/%m/%d", "%m-%d-%Y",
                "%b %d, %Y", "%d-%b-%Y", "%d %b %Y", "%B %d, %Y"]

DATE_HEADERS = ("date", "transaction date", "trans date", "posted date", "posting date", "date posted", "transaction_date")
DESC_HEADERS = ("description", "merchant", "details", "payee", "name", "transaction details", "memo", "transaction description")
AMOUNT_HEADERS = ("amount", "amount (cad)", "cad", "cad$", "transaction amount", "value", "amount ($)")
# Banks that split money out and money in into two columns.
OUT_HEADERS = ("debit", "withdrawal", "withdrawals", "money out", "debit amount", "withdrawals ($)", "debit ($)")
IN_HEADERS = ("credit", "deposit", "deposits", "money in", "credit amount", "deposits ($)", "credit ($)")
SPLIT = "||"  # FileMapping.Amount_header_name = "<out column>||<in column>"
CREDIT_TYPES = {"credit", "line of credit"}
MONTHS = ("january february march april may june july august september october november december "
          "jan feb mar apr jun jul aug sep sept oct nov dec statement transactions export csv download").split()


class ImportError_(ValueError):
    """A problem with the file the person can fix; the message is shown to them."""


class ColumnsUnknown(ImportError_):
    """MoneyNut can't tell which columns are which: ask the person to pick them."""


# ---------- reading ----------

def parse_amount(value):
    """'$1,234.50' -> Decimal('1234.50'), '(12.00)' -> Decimal('-12.00'), '' -> None."""
    value = (value or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if not value:
        return None
    if value.startswith("(") and value.endswith(")"):
        value = "-" + value[1:-1]
    return Decimal(value).quantize(Decimal('0.01'))


def parse_date(value):
    value = (value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {value!r}")


def _is_date(value):
    try:
        parse_date(value)
        return True
    except ValueError:
        return False


def _is_amount(value):
    try:
        return parse_amount(value) is not None
    except (InvalidOperation, ValueError):
        return False


def decode(data):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ImportError_("This file isn't a readable CSV.")


def read_rows(text):
    """Rows as dicts. Files without a header row (TD, for example) get
    column names col1, col2…"""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ImportError_("This file is empty.")
    first = next(csv.reader(lines[:1]))
    if any(_is_date(cell) for cell in first):
        names = [f"col{i + 1}" for i in range(max(len(r) for r in csv.reader(lines)))]
        return [dict(zip(names, r)) for r in csv.reader(lines)]
    return list(csv.DictReader(lines))


def detect_columns(headers):
    """Guess (date, description, amount) columns from a header row, or None.
    The amount may be "<out>||<in>" for banks with two amount columns."""
    lookup = {h.strip().lower(): h for h in headers if h}
    pick = lambda options: next((lookup[o] for o in options if o in lookup), None)
    date_col, desc_col, amount_col = pick(DATE_HEADERS), pick(DESC_HEADERS), pick(AMOUNT_HEADERS)
    if amount_col is None:
        out_col, in_col = pick(OUT_HEADERS), pick(IN_HEADERS)
        if out_col and in_col:
            amount_col = out_col + SPLIT + in_col
    if not (date_col and desc_col and amount_col):
        return None
    return date_col, desc_col, amount_col


def detect_headerless(rows):
    """col1… files: date column, the text column, then 1 amount or out+in amounts."""
    if not rows or "col1" not in rows[0]:
        return None
    sample = rows[:20]
    names = list(rows[0].keys())
    date_col = next((n for n in names if all(_is_date(r.get(n)) for r in sample)), None)
    desc_col = next((n for n in names if n != date_col and not any(_is_amount(r.get(n)) for r in sample)
                     and any((r.get(n) or "").strip() for r in sample)), None)
    if not (date_col and desc_col):
        return None
    money = [n for n in names[names.index(desc_col) + 1:] if all(not (r.get(n) or "").strip() or _is_amount(r.get(n)) for r in sample)]
    if len(money) >= 3 or (len(money) == 2 and any(not (r.get(money[0]) or "").strip() for r in sample)):
        # date, description, money out, money in[, balance]
        return date_col, desc_col, money[0] + SPLIT + money[1]
    if money:
        return date_col, desc_col, money[0]
    return None


def columns_for(account, rows):
    """(date, description, amount) for this account's files: its saved mapping,
    else guessed from the file. Raises ImportError_ when neither works."""
    mapping = FileMapping.objects.filter(account_id=account).first()
    if mapping:
        cols = (mapping.Date_header_name, mapping.Description_header_name, mapping.Amount_header_name)
        needed = [cols[0], cols[1], *cols[2].split(SPLIT)]
        if not rows or all(c in rows[0] for c in needed):
            return cols, mapping
    cols = (detect_columns(rows[0].keys()) if rows else None) or detect_headerless(rows)
    if cols is None:
        raise ColumnsUnknown("MoneyNut didn't recognise this file's columns. Pick them below; "
                             "it remembers them for this account.")
    return cols, None


def column_info(rows):
    """[{name, label, example}] for the column picker."""
    if not rows:
        return []
    out = []
    for i, name in enumerate(rows[0].keys()):
        if name is None:
            continue
        example = next(((r.get(name) or "").strip() for r in rows[:10] if (r.get(name) or "").strip()), "")
        label = f"Column {i + 1}" if name == f"col{i + 1}" else name
        out.append({"name": name, "label": label, "example": example[:40]})
    return out


def mapping_from(choice, rows):
    """Columns the person picked -> (date, description, amount). Raises ImportError_."""
    names = set(rows[0].keys()) if rows else set()
    date_col, desc_col = choice.get("date"), choice.get("description")
    if choice.get("split"):
        out_col, in_col = choice.get("out"), choice.get("in")
        if not (out_col and in_col) or out_col == in_col:
            raise ImportError_("Pick the money out and money in columns.")
        amount = out_col + SPLIT + in_col
        used = [date_col, desc_col, out_col, in_col]
    else:
        amount = choice.get("amount")
        used = [date_col, desc_col, amount]
    if not all(used) or len(set(used)) != len(used):
        raise ImportError_("Pick a different column for each box.")
    if not set(used) <= names:
        raise ImportError_("Those columns aren't in this file.")
    return date_col, desc_col, amount


def save_mapping(account, cols, existing):
    if existing is None:
        FileMapping.objects.create(account_id=account, Date_header_name=cols[0],
                                   Description_header_name=cols[1], Amount_header_name=cols[2])
    elif (existing.Date_header_name, existing.Description_header_name, existing.Amount_header_name) != cols:
        existing.Date_header_name, existing.Description_header_name, existing.Amount_header_name = cols
        existing.save()


# "Payment Received - Thank you", "PAYMENT - THANK YOU": only credit card statements say this.
CARD_PAYMENT = re.compile(r"payment.*thank\s*you|thank\s*you.*payment", re.I)


def card_type(account, parsed=None):
    """Credit for credit cards (by account type, or because the statement has
    card payments in it), else Debit."""
    if (account.account_type or "").strip().lower() in CREDIT_TYPES:
        return "Credit"
    if parsed and any(CARD_PAYMENT.search(desc or "") for desc, _, _ in parsed):
        return "Credit"
    return "Debit"


def parse_rows(rows, cols, card):
    """[(description, date, amount)]; stops at the first bad row with its row number."""
    date_col, desc_col, amount_col = cols
    out = []
    for n, row in enumerate(rows, start=2 if "col1" not in (rows[0] if rows else {}) else 1):
        try:
            if SPLIT in amount_col:
                out_col, in_col = amount_col.split(SPLIT)
                money_out = parse_amount(row.get(out_col)) or Decimal("0")
                money_in = parse_amount(row.get(in_col)) or Decimal("0")
                if not money_out and not money_in:
                    continue
                # Debit accounts: spending is negative. Credit cards: purchases are positive.
                amount = (money_out - money_in) if card == "Credit" else (money_in - money_out)
            else:
                amount = parse_amount(row.get(amount_col))
                if amount is None:
                    continue  # blank amount (e.g. pending hold): nothing to record
            out.append(((row.get(desc_col) or "").strip(), parse_date(row.get(date_col)), amount))
        except (ValueError, InvalidOperation) as e:
            detail = str(e) if str(e).startswith("Unrecognised") else "the amount isn't a number"
            raise ImportError_(f"Row {n}: {detail}.")
    return out


def is_card_payment(text):
    text = (text or "").lower()
    return 'thank you' in text or 'payment' in text


# Rows that are certainly you paying the card, unlike "LATE PAYMENT FEE".
SURE_PAYMENT = re.compile(r"payment.*thank\s*you|thank\s*you.*payment|payment received|^\s*payment\b", re.I)


def purchases_negative(parsed, cols=None, remembered=None, choice=None):
    """Credit cards: (are purchases written as negative amounts?, are we sure?).

    In order: what you chose, two-column files (already sorted out by parse_rows),
    the sign of a card payment (opposite of purchases), the sign nearly all rows
    use, what this card used before, then whichever sign is more common."""
    if choice is not None:
        return bool(choice), True
    if cols and SPLIT in cols[2]:
        return False, False
    sure = [a for d, _, a in parsed if a and SURE_PAYMENT.search(d or "")]
    plus = sum(1 for a in sure if a > 0)
    if plus * 2 != len(sure):
        return plus * 2 > len(sure), True
    shop = [a for d, _, a in parsed if a and not is_card_payment(d)]
    minus = sum(1 for a in shop if a < 0)
    if len(shop) >= 5 and max(minus, len(shop) - minus) >= 0.8 * len(shop):
        return minus * 2 > len(shop), True
    if remembered is not None:
        return remembered, False
    if minus * 2 != len(shop):
        return minus * 2 > len(shop), False
    return any(a > 0 and is_card_payment(d) for d, _, a in parsed), False


def remember_sign(account, negative):
    """Keep the sign for this card's next files (small ones may not show it)."""
    FileMapping.objects.filter(account_id=account).update(purchases_negative=negative)


def load(account, text, card=None):
    """Read a file for an account: (parsed rows, columns, existing mapping, card type).
    card is "Credit"/"Debit" when you picked it, else worked out."""
    rows = read_rows(text)
    cols, mapping = columns_for(account, rows)
    if card not in ("Credit", "Debit"):
        card = card_type(account, parse_rows(rows, cols, card_type(account)))
    return parse_rows(rows, cols, card), cols, mapping, card


def already_in(account, parsed):
    """How many rows are already saved in this account."""
    if not parsed:
        return 0
    days = [day for _, day, _ in parsed]
    saved = set(trans.objects.filter(Accounts_id=account, date__gte=min(days), date__lte=max(days))
                .values_list("description", "date", "amount"))
    return sum(1 for desc, day, amount in parsed if (desc, day, abs(amount)) in saved)


def to_fix(user, account, parsed, negative):
    """Card rows saved earlier with purchases and refunds the wrong way round:
    [(saved row, is it a purchase?)]. Anything you set by hand is left alone."""
    want = {}
    for desc, day, amount in parsed:
        if amount and not is_card_payment(desc):
            want.setdefault((desc, day, abs(amount)), set()).add((amount < 0) == negative)
    if not want:
        return []
    days = [key[1] for key in want]
    out = []
    for t in (trans.objects.filter(user_id=user, Accounts_id=account, date__gte=min(days), date__lte=max(days))
              .select_related("category_id")):
        sides = want.get((t.description, t.date, t.amount))
        if not sides or len(sides) > 1:  # bought and refunded the same day: can't tell which this is
            continue
        purchase = next(iter(sides))
        name = t.category_id.categories_name if t.category_id else "unassigned"
        if purchase and t.IO == "income" and name == "refund or cashback" and t.category_source in ("rule", "keyword"):
            out.append((t, True))
        elif not purchase and t.IO == "expense" and (name == "unassigned" or t.category_source in ("auto", "keyword")):
            out.append((t, False))
    return out


# ---------- which account ----------

def norm(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def file_key(filename):
    """The file name without dates, numbers and month words, used to remember
    which account a file belongs to (e.g. 'rbc visa')."""
    stem = re.sub(r"\.[a-z0-9]+$", "", (filename or "").lower())
    words = [w for w in norm(re.sub(r"\d+", " ", stem)).split() if w not in MONTHS]
    return " ".join(words)


def _quick_rows(text):
    """Rows for matching only (no saved mapping needed); [] when unreadable."""
    try:
        rows = read_rows(text)
        cols = (detect_columns(rows[0].keys()) if rows else None) or detect_headerless(rows)
        return parse_rows(rows, cols, "Debit") if cols else []
    except (ImportError_, ValueError):
        return []


def _overlap(accounts, text):
    rows = _quick_rows(text)[:200]
    if not rows:
        return None
    best, best_n = None, 0
    for acc in accounts:
        n = already_in(acc, rows)
        if n > best_n:
            best, best_n = acc, n
    return best


def guess_account(user, accounts, filename, text):
    """(account or None, why) from the file name, then the transactions in it."""
    accounts = list(accounts)
    key = file_key(filename)
    name = norm(re.sub(r"\.[a-z0-9]+$", "", filename or ""))
    squashed = name.replace(" ", "")

    rule = UploadRule.objects.filter(user=user, key=key, account__in=accounts).first() if key else None
    if rule:
        return rule.account, "you picked it last time"

    digits = re.findall(r"\d{4,}", name)
    by_number = [a for a in accounts if a.account_number and any(
        re.sub(r"\D", "", a.account_number).endswith(d) or d.endswith(re.sub(r"\D", "", a.account_number)[-4:])
        for d in digits if len(re.sub(r"\D", "", a.account_number)) >= 4)]
    if len(by_number) == 1:
        return by_number[0], "account number in the file name"

    by_name = [a for a in accounts if a.account_name and norm(a.account_name)
               and (f" {norm(a.account_name)} " in f" {name} " or norm(a.account_name).replace(" ", "") in squashed)]
    if by_name:
        longest = max(len(norm(a.account_name)) for a in by_name)
        by_name = [a for a in by_name if len(norm(a.account_name)) == longest]
        if len(by_name) == 1:
            return by_name[0], "account name in the file name"

    by_bank = [a for a in accounts if a.Bank_id and a.Bank.Bank and norm(a.Bank.Bank)
               and f" {norm(a.Bank.Bank)} " in f" {name} "]
    if len(by_bank) == 1:
        return by_bank[0], "bank name in the file name"

    pool = by_number or by_name or by_bank or accounts
    match = _overlap(pool, text)
    if match:
        return match, "same transactions as this account"
    return None, ""


def remember(user, filename, account):
    key = file_key(filename)
    if key:
        UploadRule.objects.update_or_create(user=user, key=key, defaults={"account": account})


# ---------- saving ----------

def save_rows(user, account, parsed, card=None, negative=None):
    """Save parsed rows into an account; returns (imported, auto-categorised).
    Rows already saved are skipped. All or nothing.
    negative: credit card purchases are negative amounts (worked out when not given)."""
    card = card or card_type(account)

    def cats(sub_name, main_name):
        return (categories_table.objects.get(user_id=user, categories_name=sub_name),
                main_category.objects.get(user_id=user, category_name=main_name))

    # Some credit-card exports show purchases as negative and payments as positive.
    if negative is None:
        negative = purchases_negative(parsed)[0]

    keywords = list(categorization.objects.filter(user_id=user).select_related('category_id__main_category_id'))
    unassigned = cats('unassigned', 'unassigned')
    model, names = build_model(user)
    categories_by_id = {c.id: c for c in categories_table.objects.filter(user_id=user).select_related('main_category_id')}
    imported = auto_count = 0
    history = alerts.History(trans.objects.filter(user_id=user, IO='expense').values_list('description', 'amount'))

    with db_transaction.atomic():
        if card == 'Credit':
            for t, purchase in to_fix(user, account, parsed, negative):
                t.needs_review, t.auto_confidence, t.auto_reason = False, None, ''
                t.alert_level = t.alert_reason = ''
                if purchase:
                    match = match_keyword(keywords, t.description)
                    if match and match.category_id:
                        t.category_id, t.main_category_id = match.category_id, match.category_id.main_category_id
                        t.category_source = 'keyword'
                    else:
                        t.category_id, t.main_category_id = unassigned
                        t.category_source = 'manual'
                    t.IO = 'expense'
                    if t.category_id == unassigned[0]:
                        auto_count += apply_prediction(t, model, names, categories_by_id)
                else:
                    t.category_id, t.main_category_id = cats('refund or cashback', 'cashback')
                    t.category_source, t.IO = 'rule', 'income'
                t.save()
        for description, date, amount in parsed:
            text = description.lower()
            match = match_keyword(keywords, description)
            if match and match.category_id:
                category, category_main = match.category_id, match.category_id.main_category_id
                source = 'keyword'
            else:
                category, category_main = unassigned
                source = 'manual'

            if card == 'Credit' and is_card_payment(text):
                category, category_main = cats('credit card payment', 'credit card payment')
                IO = 'credit card payment'
            elif card == 'Credit' and amount and (amount < 0) == negative:
                IO = 'expense'
            elif card == 'Credit' and amount:
                category, category_main = cats('refund or cashback', 'cashback')
                IO = 'income'
            elif card == 'Debit' and ('visa' in text or 'mastercard' in text or 'neo' in text):
                IO = 'expense'
                category, category_main = cats('credit card payment', 'credit card payment')
            elif card == 'Debit' and amount < 0 and 'e-transfer' in text:
                IO = 'expense'
                category, category_main = unassigned
            elif card == 'Debit' and amount > 0 and 'e-transfer' in text:
                IO = 'income'
                category, category_main = cats('income', 'income')
            elif card == 'Debit' and amount < 0 and 'transfer' in text:
                IO = 'transfer-out'
                category, category_main = cats('transfer', 'transfer')
            elif card == 'Debit' and amount > 0 and 'transfer' in text:
                IO = 'transfer-in'
                category, category_main = cats('transfer', 'transfer')
            elif card == 'Debit' and amount < 0:
                IO = 'expense'
            else:
                IO = 'income'
                category, category_main = cats('income', 'income')

            # Skip rows already imported (same file uploaded twice, overlapping statements).
            # Matched on what the bank sent, so a category changed since then doesn't create a copy.
            # Checked across everyone, so both people uploading a joint account is fine.
            if trans.objects.filter(description=description, date=date,
                                    amount=abs(amount), Accounts_id=account).exists():
                continue
            if category != unassigned[0] and source != 'keyword':
                source = 'rule'
            t = trans(user_id=user, description=description, date=date, amount=abs(amount),
                      category_id=category, main_category_id=category_main, IO=IO,
                      Accounts_id=account, family_id=None, category_source=source)
            if IO == 'expense' and category == unassigned[0]:
                auto_count += apply_prediction(t, model, names, categories_by_id)
            if IO == 'expense':
                level, reason = alerts.assess(description, abs(amount), history,
                                              t.category_id.categories_name if t.category_id else "")
                t.alert_level, t.alert_reason = level, reason[:255]
                history.add(description, abs(amount))
            t.save()
            imported += 1
    return imported, auto_count


def match_keyword(keywords, description):
    """First keyword whose text appears in the transaction description."""
    text = (description or "").lower()
    for kw in keywords:
        if kw.keyword and kw.keyword.lower() in text:
            return kw
    return None
