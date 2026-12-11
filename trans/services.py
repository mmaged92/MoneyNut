"""Glue between the auto-categoriser and the database."""
from .autocat import (AUTO_THRESHOLD, RULE_CATEGORIES, Categorizer, find_recurring, hint_category, merchant_key,
                      suggest_keyword)
from .models import trans
from target.models import categories_table


def training_rows(user):
    """Expense transactions whose category a person chose or approved."""
    return list(
        trans.objects.filter(user_id=user, IO='expense', needs_review=False)
        .exclude(category_id=None)
        .exclude(category_id__categories_name__in=RULE_CATEGORIES)
        .values_list('description', 'amount', 'category_id', 'date')
    )


def category_names(user):
    return dict(categories_table.objects.filter(user_id=user).values_list('id', 'categories_name'))


def build_model(user):
    return Categorizer().fit(training_rows(user)), category_names(user)


def apply_prediction(transaction, model, names, categories_by_id):
    """Set an automatic category on one expense transaction if confident enough.

    Returns True when a category was applied. The transaction is not saved.
    """
    cat_id, confidence, reason = model.predict(transaction.description, transaction.amount, names)
    if cat_id is None or confidence < AUTO_THRESHOLD:
        return False
    category = categories_by_id.get(cat_id)
    if category is None:
        return False
    transaction.category_id = category
    transaction.main_category_id = category.main_category_id
    transaction.category_source = 'auto'
    transaction.needs_review = True
    transaction.auto_confidence = confidence
    transaction.auto_reason = reason[:255]
    return True


FIELDS = ['category_id', 'main_category_id', 'category_source', 'needs_review', 'auto_confidence', 'auto_reason']


def auto_categorize_unassigned(user):
    """Run the model over unassigned expenses, and re-check earlier guesses not reviewed yet.

    Returns how many transactions now carry an automatic category.
    """
    model, names = build_model(user)
    if not model.trained:
        return 0
    categories_by_id = {c.id: c for c in categories_table.objects.filter(user_id=user).select_related('main_category_id')}
    unassigned = next((c for c in categories_by_id.values() if c.categories_name == 'unassigned'), None)
    base = trans.objects.filter(user_id=user, IO='expense')
    pending = (base.filter(category_id__categories_name='unassigned') | base.filter(category_id=None)
               | base.filter(needs_review=True, category_source='auto'))
    done = 0
    for t in pending.distinct():
        if apply_prediction(t, model, names, categories_by_id):
            done += 1
        elif t.category_source == 'auto':
            # An earlier guess the model no longer stands behind goes back to unassigned.
            t.category_id = unassigned
            t.main_category_id = unassigned.main_category_id if unassigned else None
            t.category_source, t.needs_review, t.auto_confidence, t.auto_reason = 'manual', False, None, ''
        else:
            continue
        t.save(update_fields=FIELDS)
    return done


def recurring_charges(user):
    """Repeating charges; ``user`` may be a user or a Personal/Family scope."""
    from budgetapp.scope import as_scope
    scope = as_scope(user)
    rows = scope.transactions().filter(IO='expense').values_list('description', 'date', 'amount', 'category_id')
    found = find_recurring(rows)
    # Category names come from whoever categorised each charge (joint accounts).
    names = dict(categories_table.objects.filter(id__in={i['category_id'] for i in found.values()})
                 .values_list('id', 'categories_name'))
    for item in found.values():
        item['category'] = names.get(item['category_id'], '')
    return sorted(found.values(), key=lambda r: r['next_date'])


def similar_transactions(user, transaction):
    """Other transactions from the same merchant, for the 'remember this' prompt."""
    key = merchant_key(transaction.description)
    if not key:
        return []
    return [t for t in trans.objects.filter(user_id=user, IO='expense').exclude(id=transaction.id)
            .only('id', 'description', 'category_id')
            if merchant_key(t.description) == key]


def unassigned_groups(user, k=3):
    """Unassigned spending grouped by merchant, each with up to ``k`` guesses,
    biggest groups first. Nothing is changed."""
    from collections import OrderedDict
    from budgetapp.scope import editable_transactions
    model, names = build_model(user)
    by_name = {n: i for i, n in names.items()}
    choosable = {i: n for i, n in names.items() if n not in RULE_CATEGORIES}
    qs = (editable_transactions(user).filter(IO='expense')
          .filter(category_id__categories_name='unassigned')
          .order_by('-date').values_list('id', 'description', 'amount', 'date'))
    groups = OrderedDict()
    for tid, desc, amount, day in qs:
        key = merchant_key(desc) or (desc or '').strip().lower()[:30] or '(no description)'
        g = groups.setdefault(key, {"key": key, "ids": [], "examples": [], "total": 0.0,
                                    "first": day, "last": day, "description": desc, "amount": amount})
        g["ids"].append(tid)
        g["total"] += float(amount or 0)
        g["first"] = min(g["first"], day)
        g["last"] = max(g["last"], day)
        if desc not in g["examples"] and len(g["examples"]) < 3:
            g["examples"].append(desc)
    out = []
    for g in groups.values():
        guesses = []
        for cat, conf, reason in model.suggestions(g["description"], g["amount"], names, k):
            if cat in choosable:
                guesses.append({"category": choosable[cat], "confidence": conf, "reason": reason})
        hint = hint_category(g["description"])
        if hint and hint in by_name and hint not in [x["category"] for x in guesses]:
            entry = {"category": hint, "confidence": None, "reason": "A common merchant for this category"}
            # A known merchant beats a weak guess from your history.
            if not guesses or guesses[0]["confidence"] < 0.5:
                guesses.insert(0, entry)
            else:
                guesses.append(entry)
        g["guesses"] = guesses[:k]
        g["count"] = len(g["ids"])
        g["total"] = round(g["total"], 2)
        g["keyword"] = suggest_keyword(g["description"])
        del g["description"], g["amount"]
        out.append(g)
    out.sort(key=lambda g: (-g["count"], -g["total"]))
    return out
