"""Glue between the auto-categoriser and the database."""
from .autocat import AUTO_THRESHOLD, RULE_CATEGORIES, Categorizer, find_recurring, merchant_key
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


def auto_categorize_unassigned(user):
    """Run the model over unassigned expense transactions. Returns how many were categorised."""
    model, names = build_model(user)
    if not model.trained:
        return 0
    categories_by_id = {c.id: c for c in categories_table.objects.filter(user_id=user).select_related('main_category_id')}
    pending = trans.objects.filter(user_id=user, IO='expense').filter(
        category_id__categories_name='unassigned') | trans.objects.filter(user_id=user, IO='expense', category_id=None)
    done = 0
    for t in pending:
        if apply_prediction(t, model, names, categories_by_id):
            t.save(update_fields=['category_id', 'main_category_id', 'category_source',
                                  'needs_review', 'auto_confidence', 'auto_reason'])
            done += 1
    return done


def recurring_charges(user):
    rows = trans.objects.filter(user_id=user, IO='expense').values_list('description', 'date', 'amount', 'category_id')
    found = find_recurring(rows)
    names = category_names(user)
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
