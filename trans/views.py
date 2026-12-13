from django.shortcuts import render, redirect, get_object_or_404
from django.db import transaction as db_transaction
from .models import trans, categorization,FileMapping
import csv
from decimal import Decimal
from budgetapp.jsonresponse import JsonResponse
from target.models import categories_table, main_category
from accounts.models import Bank, Accounts
from datetime import datetime, timedelta
from django.core import serializers
from django.contrib.auth.decorators import login_required
import json
from django.contrib import messages
import io
from datetime import datetime
from family.models import familyMemebers
from budgetapp.scope import editable_transactions, visible_accounts, get_scope
from .services import build_model, apply_prediction, auto_categorize_unassigned, recurring_charges, training_rows
from .autocat import suggest_keyword, evaluate, RULE_CATEGORIES
from . import alerts
import logging

logger = logging.getLogger(__name__)


# file_path = 'C:/Users/mahmo/OneDrive/Desktop/Budget/keyword.csv'
# with open(file_path, newline='', encoding='utf-8-sig' ) as csvfile:
#     reader = csv.DictReader(csvfile) 
#     for row in reader:
#         print(row['keyword'], row['category'])
#         keyword = row['keyword']
#         category_id = categories_table.objects.get(id=row['category'])  
#         categorization.objects.create(user_id=1, keyword=keyword, category_id = category_id)

ios = ['income', 'expense', 'credit card payment', 'refund or cashback', 'transfer-in','transfer-out']
card_types = ['Credit' , 'Debit']
accounts = ['Chequing', ' Saving', 'Credit']

# Reading files and saving rows lives in importer.py (shared with the drop-or-upload screen).
from .importer import (DATE_FORMATS, detect_columns, match_keyword, parse_amount, parse_date,  # noqa: F401
                       ImportError_)
from . import importer


@login_required
def trans_add(request):
    user = request.user
    family_id = None  # joint accounts are shared by account, not by stamping rows
    isfamily = False
    categories = categories_table.objects.filter(user_id=user)
    account_names = visible_accounts(user).order_by('account_name')

    mapping_required = False
    file_upload_success = 'pending'
    Single_entry_success = False
    
    if request.method == "POST":
        input_type = request.POST.get('input_type')
        if input_type =='file_upload':
                    
            
            card_type = request.POST.get('card_type')
            account_name = request.POST.get('account_name')
            
            file_path = request.FILES.get('file_path')

            if not file_path or not account_name or not card_type:
                return redirect("trans_page")
            account_id = _pick_account(user, account_name)
            if account_id is None:
                return redirect("trans_page")
            try:
                rows = importer.read_rows(importer.decode(file_path.read()))
                if not FileMapping.objects.filter(account_id=account_id).exists():
                    # Most bank exports name their columns; set the mapping up automatically when we can.
                    if (importer.detect_columns(rows[0].keys()) if rows else None) is None and not importer.detect_headerless(rows):
                        return redirect('/trans/?mapping_required=1')
                cols, mapping = importer.columns_for(account_id, rows)
            except ImportError_:
                if FileMapping.objects.filter(account_id=account_id).exists():
                    return redirect('/trans/?check_mapping=1')
                return redirect('/trans/?file_upload_fail=1')
            try:
                parsed = importer.parse_rows(rows, cols, card_type)
                importer.save_mapping(account_id, cols, mapping)
                negative, sure = importer.purchases_negative(parsed, cols, mapping.purchases_negative if mapping else None)
                if card_type == 'Credit' and sure:
                    importer.remember_sign(account_id, negative)
                imported, auto_count = importer.save_rows(user, account_id, parsed, card_type, negative)
                return redirect(f'/trans/?file_upload_success=1&imported={imported}&auto={auto_count}')
            except Exception:
                logger.exception("CSV import failed for user %s", user.pk)
                return redirect('/trans/?file_upload_fail=1')


        if input_type =='single_entry':  
            user = request.user
            description = request.POST.get('description')
            date = request.POST.get('date')
            amount = request.POST.get('amount')
            category = request.POST.get('category')

            account_name = request.POST.get('account_name_se')
            IO = request.POST.get('IO')
            
            if not description or not date or not amount or not category or not account_name or not IO:
                return redirect("trans_page")
            
            account_id = _pick_account(user, account_name)
            if account_id is None:
                return redirect("trans_page")
            
            try:
                category = categories_table.objects.get(user_id=user,categories_name=category)
                category_main = category.main_category_id
            except Exception:
                category_name = categories_table.objects.get(user_id=user,categories_name='unassigned')
                category = category_name
                category_main = main_category.objects.get(user_id=user,category_name='unassigned')
            family_id = None
            if not trans.objects.filter(description=description,date=date,amount=amount, Accounts_id=account_id).exists():
                trans.objects.create(user_id=user,description=description,date=date,amount=amount, category_id = category,main_category_id= category_main ,IO = IO, Accounts_id=account_id, family_id=family_id)
            Single_entry_success = False
            return redirect('/trans/?Single_entry_success=1')
    context = {
                        'card_types': card_types, 
                        'categories':categories, 
                        'ios':ios, 
                        'account_names':account_names,
                        "isfamily":isfamily                        
                }      
    return render(request, 'trans/trans.html', context)

def _pick_account(user, account_name):
    """An account the user can upload to, by name; their own wins if a shared one has the same name."""
    from django.db.models import Case, When, IntegerField
    return (visible_accounts(user).filter(account_name=account_name)
            .annotate(mine=Case(When(user_id=user, then=0), default=1, output_field=IntegerField()))
            .order_by('mine').first())


@login_required
def trans_edit(request):
    return JsonResponse({}, status=405)

@login_required
def trans_search(request):
    """Quick search for the Ctrl+K box: the user's latest matching transactions."""
    from django.db.models import Q
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    rows = (get_scope(request).transactions()
            .filter(Q(description__icontains=q) | Q(notes__icontains=q) | Q(category_id__categories_name__icontains=q))
            .select_related('category_id')
            .order_by('-date', '-id')[:8])
    return JsonResponse([{
        "id": t.id,
        "date": t.date,
        "description": t.description,
        "amount": t.amount,
        "IO": t.IO,
        "category": t.category_id.categories_name if t.category_id else "unassigned",
    } for t in rows], safe=False)


@login_required
def trans_all(request):
    """All of the user's transactions, newest first, in one query."""
    rows = (get_scope(request).transactions()
            .select_related('category_id', 'main_category_id', 'Accounts_id__Bank')
            .order_by('-date', '-id'))
    transactions_list = []
    for t in rows:
        account = t.Accounts_id
        transactions_list.append({
            "transaction_id": t.id,
            "Date": t.date,
            "Description": t.description,
            "Amount": t.amount,
            "IO": t.IO,
            "Category": t.category_id.categories_name if t.category_id else "unassigned",
            "category_id": t.category_id.id if t.category_id else "",
            "Category_Main": t.main_category_id.category_name if t.main_category_id else "",
            "Account Name": account.account_name if account else "",
            "Account_id": account.id if account else "",
            "Account Number": account.account_number if account else "",
            "Account Type": account.account_type if account else "",
            "Bank": account.Bank.Bank if account and account.Bank else "",
            "needs_review": t.needs_review,
            "source": t.category_source,
            "confidence": t.auto_confidence,
            "reason": t.auto_reason,
            "notes": t.notes,
            "alert": "" if t.alert_cleared else t.alert_level,
            "alert_reason": t.alert_reason,
        })
    return JsonResponse(transactions_list, safe=False)


def remember_suggestion(user, transaction):
    """After a manual change, offer to make it a keyword rule if the merchant shows up elsewhere."""
    category = transaction.category_id
    if transaction.IO != 'expense' or not category or category.categories_name in RULE_CATEGORIES:
        return None
    keyword = suggest_keyword(transaction.description)
    if not keyword or categorization.objects.filter(user_id=user, keyword__iexact=keyword).exists():
        return None
    # Count exactly what "apply to similar" would change, using the same keyword match.
    others = (trans.objects.filter(user_id=user, IO='expense', description__icontains=keyword)
              .exclude(id=transaction.id).exclude(category_id=category)
              .exclude(category_id__categories_name__in=RULE_CATEGORIES - {'unassigned'}).count())
    return {"keyword": keyword, "category": category.categories_name,
            "similar_count": others, "transaction_id": transaction.id}


def _ids(data):
    ids = data.get('ids') or data.get('transaction_id') or []
    return ids if isinstance(ids, list) else [ids]


@login_required
def review_approve(request):
    """Mark automatically categorised transactions as checked."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    updated = editable_transactions(request.user).filter(id__in=_ids(json.loads(request.body)),
                                   needs_review=True).update(needs_review=False, category_source='confirmed')
    return JsonResponse({'status': 'approved', 'count': updated})


@login_required
def bulk_category(request):
    """Set one category on many transactions at once."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    data = json.loads(request.body)
    category = get_object_or_404(categories_table, user_id=request.user, categories_name=data.get('category'))
    qs = editable_transactions(request.user).filter(id__in=_ids(data))
    count = qs.update(category_id=category, main_category_id=category.main_category_id,
                      category_source='manual', needs_review=False, auto_confidence=None, auto_reason='')
    if category.categories_name == 'income':
        qs.update(IO='income')
    elif category.categories_name == 'refund or cashback':
        qs.update(IO='income')
    elif category.categories_name not in ('transfer', 'credit card payment'):
        qs.update(IO='expense')
    return JsonResponse({'status': 'updated', 'count': count,
                         'main_cat': category.main_category_id.category_name if category.main_category_id else ''})


@login_required
def remember_keyword(request):
    """Save a keyword rule from a manual change, optionally applying it to similar transactions."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    user = request.user
    data = json.loads(request.body)
    keyword = (data.get('keyword') or '').strip()
    category = get_object_or_404(categories_table, user_id=user, categories_name=data.get('category'))
    if len(keyword) < 2:
        return JsonResponse({'error': 'Keyword too short'}, status=400)
    family = familyMemebers.objects.filter(user_id=user).first()
    categorization.objects.get_or_create(user_id=user, keyword=keyword, category_id=category,
                                         defaults={'family_id': family.family_id if family else None})
    applied = 0
    if data.get('apply_similar'):
        applied = (trans.objects.filter(user_id=user, IO='expense', description__icontains=keyword)
                   .exclude(category_id__categories_name__in=RULE_CATEGORIES - {'unassigned'})
                   .exclude(category_id=category)
                   .update(category_id=category, main_category_id=category.main_category_id,
                           category_source='keyword', needs_review=False, auto_confidence=None, auto_reason=''))
    return JsonResponse({'status': 'saved', 'applied': applied})


@login_required
def autocategorize(request):
    """Run the learned model over unassigned expenses."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    return JsonResponse({'status': 'done', 'count': auto_categorize_unassigned(request.user)})


@login_required
def autocat_status(request):
    """Counts for the review banner, a self-test of the model, and detected recurring charges."""
    user = request.user
    base = trans.objects.filter(user_id=user)
    return JsonResponse({
        'needs_review': base.filter(needs_review=True).count(),
        'unassigned_expenses': base.filter(IO='expense', category_id__categories_name='unassigned').count(),
        'learned_from': len(training_rows(user)),
        'self_test': evaluate(training_rows(user)),
        'recurring': recurring_charges(user),
    })


@login_required
def split_transaction(request):
    """Split one transaction into several with their own categories; the parts must add up."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    data = json.loads(request.body)
    original = get_object_or_404(editable_transactions(request.user), id=data.get('transaction_id'))
    parts = data.get('parts') or []
    try:
        amounts = [Decimal(str(p['amount'])).quantize(Decimal('0.01')) for p in parts]
    except Exception:
        return JsonResponse({'error': 'Every part needs an amount'}, status=400)
    if len(parts) < 2 or any(a <= 0 for a in amounts):
        return JsonResponse({'error': 'Split into at least two positive amounts'}, status=400)
    if sum(amounts) != original.amount:
        return JsonResponse({'error': f'Parts add up to {sum(amounts)}, but the transaction is {original.amount}'}, status=400)
    categories = []
    for p in parts:
        c = categories_table.objects.filter(user_id=request.user, categories_name=p.get('category')).first()
        if c is None:
            return JsonResponse({'error': f"Unknown category {p.get('category')!r}"}, status=400)
        categories.append(c)
    with db_transaction.atomic():
        created = []
        for amount, category in zip(amounts[1:], categories[1:]):
            created.append(trans.objects.create(
                user_id=original.user_id, family_id=original.family_id, description=original.description,
                date=original.date, amount=amount, IO=original.IO, Accounts_id=original.Accounts_id,
                category_id=category, main_category_id=category.main_category_id, category_source='manual',
                notes=f"Split from transaction #{original.id}"))
        original.amount = amounts[0]
        original.category_id = categories[0]
        original.main_category_id = categories[0].main_category_id
        original.category_source, original.needs_review = 'manual', False
        original.notes = (original.notes + " (split)").strip()[:500]
        original.save()
    return JsonResponse({'status': 'split', 'ids': [original.id] + [t.id for t in created]})


@login_required
def alert_clear(request):
    """Mark flagged transactions as fine (they stop showing and won't be emailed)."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    n = editable_transactions(request.user).filter(id__in=_ids(json.loads(request.body))).update(alert_cleared=True)
    return JsonResponse({'status': 'cleared', 'count': n})


@login_required
def alert_scan(request):
    """Check the last 30 days of spending for anything unusual."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    return JsonResponse({'status': 'done', 'flagged': alerts.scan_recent(request.user, days=30)})


@login_required
def notes_update(request):
    if request.method != 'PUT':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    data = json.loads(request.body)
    t = get_object_or_404(editable_transactions(request.user), id=data.get('transaction_id'))
    t.notes = (data.get('new_value') or '')[:500]
    t.save(update_fields=['notes'])
    return JsonResponse({'status': 'updated', 'new_value': t.notes})


@login_required

def trans_view(request):
    user= request.user
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    
    
    return render(request, 'trans/view.html',{"isfamily":isfamily})

@login_required
def Account_get(request):
    user = request.user
    accounts = visible_accounts(user).order_by('account_name')
    account_list = []
    for account in accounts:
        account_list.append(account.account_name)
    return JsonResponse(account_list, safe=False)


@login_required
def IO_get(request):
    return JsonResponse(ios, safe=False)

@login_required
def description_update(request):
    if request.method =='PUT':
        data = json.loads(request.body)
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')
        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        update_value.description = new_value
        update_value.save()
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def amount_update(request):
    if request.method =='PUT':
        data = json.loads(request.body)
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')
        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        update_value.amount = new_value
        update_value.save()
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def category_update(request):
    user=request.user
    if request.method =='PUT':
        data = json.loads(request.body)
        category_id = data.get('category_id')
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')
        
        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        new_category_id = categories_table.objects.get(user_id=user,categories_name=new_value)
        update_value.category_id = new_category_id
        update_value.main_category_id = new_category_id.main_category_id
        if new_value in ('income', 'refund or cashback'):
            update_value.IO = 'income'
        elif new_value not in ('transfer', 'credit card payment'):
            # transfers and card payments keep their direction (in/out, debit/credit side)
            update_value.IO = 'expense'
        update_value.category_source = 'manual'
        update_value.needs_review = False
        update_value.auto_confidence = None
        update_value.auto_reason = ''
        update_value.save()
        main_cat = new_category_id.main_category_id
        return JsonResponse({'status': 'updated', 'new_value': new_value,
                             'main_cat': main_cat.category_name if main_cat else '',
                             'suggestion': remember_suggestion(user, update_value)})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def IO_update(request):
    
    if request.method =='PUT':
        user=request.user
        data = json.loads(request.body)
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')
        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        update_value.IO = new_value
        category = None
        if new_value == 'income':
            category = categories_table.objects.filter(user_id=user,categories_name="income").first()
        if new_value == 'expense':
            category = categories_table.objects.filter(user_id=user,categories_name="unassigned").first()
        if category:
            update_value.category_id = category
            update_value.main_category_id = category.main_category_id
            update_value.category_source = 'manual'
            update_value.needs_review = False
        update_value.save()

        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def account_update(request):
    if request.method =='PUT':
        user = request.user
        data = json.loads(request.body)
        Account_id = data.get('Account_id')
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')

        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        new_account_id = _pick_account(user, new_value)
        if new_account_id is None:
            return JsonResponse({'error': 'Unknown account'}, status=400)
        update_value.Accounts_id = new_account_id
        update_value.save()
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def date_update(request):
    if request.method =='PUT':
        user = request.user
        data = json.loads(request.body)
        new_value = data.get('new_value')
        transaction_id = data.get('transaction_id')

        update_value = get_object_or_404(editable_transactions(request.user), id=transaction_id)
        update_value.date = new_value
        update_value.save()
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def transaction_delete(request):
    if request.method == 'DELETE':
        data = json.loads(request.body)
        # print(data)
        transaction_id = data.get('transaction_id')

        ids = transaction_id if isinstance(transaction_id, list) else [transaction_id]
        editable_transactions(request.user).filter(id__in=ids).delete()

        return JsonResponse({'status': 'deleted', 'keyword_id': transaction_id})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def keyword_insert(request):
    user = request.user
    if familyMemebers.objects.filter(user_id=user).exists():
        family_id = familyMemebers.objects.get(user_id=user)
        family_id = family_id.family_id
    else:
        family_id = None   
    if request.method == "POST":
        keyword = request.POST.get('new_keyword')
        category_id = request.POST.get('category_id')
        if not keyword or not category_id:
            return redirect("keyword")
        if keyword and category_id:
            category_id = get_object_or_404(categories_table, user_id=user, id=category_id)
            if not categorization.objects.filter(user_id=user,keyword=keyword, category_id = category_id).exists():    
                categorization.objects.create(user_id=user,keyword=keyword, category_id = category_id,family_id=family_id)
        else:
            pass


        
    category_list = categories_table.objects.filter(user_id=user)
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False

    return render(request, 'trans/keyword.html', { 'category_list' : category_list,"isfamily":isfamily})

@login_required
def keyword_all(request):
    user = request.user
    keywords = categorization.objects.filter(user_id=user)
    keywords_dic =[]
    for keyword in keywords:
        keywords_dic.append({"keyword_id":keyword.id,"keyword":keyword.keyword, "category_id":keyword.category_id.id, "category":keyword.category_id.categories_name})

    return JsonResponse(keywords_dic, safe=False)

@login_required
def keyword_delete(request):
    if request.method == 'DELETE':
        data = json.loads(request.body)
        keyword_id = data.get('keyword_id')
        user = request.user
        ids = keyword_id if isinstance(keyword_id, list) else [keyword_id]
        deleted = list(categorization.objects.filter(user_id=user, id__in=ids))
        categorization.objects.filter(user_id=user, id__in=ids).delete()

        # Only re-check transactions that this keyword had categorised;
        # everything else (including manual choices) is left alone.
        remaining = list(categorization.objects.filter(user_id=user))
        unassigned = categories_table.objects.filter(user_id=user, categories_name='unassigned').first()
        for kw in deleted:
            affected = trans.objects.filter(user_id=user, category_id=kw.category_id,
                                            description__icontains=kw.keyword)
            for transaction in affected:
                match = match_keyword(remaining, transaction.description)
                new_category = match.category_id if match else unassigned
                transaction.category_id = new_category
                transaction.main_category_id = new_category.main_category_id if new_category else None
                transaction.save()
        return JsonResponse({'status': 'deleted', 'keyword_id': keyword_id})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def keyword_update(request):
    if request.method == 'PUT':
        data = json.loads(request.body)
        keyword_id = data.get('keyword_id')
        new_value = data.get('new_value')

        category_update = get_object_or_404(categorization, user_id=request.user, id=keyword_id)
        category_update.keyword = new_value
        category_update.save()
                
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def keyword_category_get(request):
    user = request.user
    category_list = categories_table.objects.filter(user_id=user)
    category_options = []
    for category in category_list:
        category_options.append(category.categories_name)

    return JsonResponse(category_options, safe=False)

@login_required
def keyword_category_update(request):
    user = request.user
    if request.method =='PUT':
        data = json.loads(request.body)
        category_id = data.get('category_id')
        new_value = data.get('new_value')
        keyword_id = data.get('keyword_id')
        category_update = get_object_or_404(categorization, user_id=request.user, id=keyword_id)
        new_category_id = categories_table.objects.get(user_id=user,categories_name=new_value)
        category_update.category_id = new_category_id
        category_update.save()
                
        return JsonResponse({'status': 'updated', 'new_value': new_value})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def refresh_categorization(request):
    user = request.user
    trans_list = trans.objects.filter(user_id=user)
    if request.method == 'PUT':
        keywords = list(categorization.objects.filter(user_id=user))
        for transaction in trans_list:
            match = match_keyword(keywords, transaction.description)
            if match and match.category_id and transaction.category_id != match.category_id:
                transaction.category_id = match.category_id
                transaction.main_category_id = match.category_id.main_category_id
                transaction.save()
        return JsonResponse({'status': 'updated'})
    return JsonResponse({'error': 'Invalid method'}, status=405)

@login_required
def file_mapping(request):
    if request.method == 'GET':
        account = get_object_or_404(visible_accounts(request.user), id=request.GET.get('account'))
        m = FileMapping.objects.filter(account_id=account).first()
        if m is None:
            return JsonResponse({'mapping': None})
        out_col, _, in_col = (m.Amount_header_name or '').partition(importer.SPLIT)
        return JsonResponse({'mapping': {'date': m.Date_header_name, 'description': m.Description_header_name,
                                         'split': bool(in_col), 'amount': '' if in_col else out_col,
                                         'out': out_col if in_col else '', 'in': in_col}})
    if request.method == 'POST':
        data = json.loads(request.body)
        Date_column_name = data.get('Date_column_name')
        Description_column_name = data.get('Description_column_name')
        Amount_column_name = data.get('Amount_column_name')
        account_name_mapping_id = data.get('account_name_mapping')
        # print(Date_column_name,Description_column_name,Amount_column_name,account_name_mapping_id)
        if not Date_column_name or not Description_column_name or not Amount_column_name or not account_name_mapping_id:
            return JsonResponse({'error': 'All fields are required'}, status=400)
        account = get_object_or_404(visible_accounts(request.user), id=account_name_mapping_id)
        if not FileMapping.objects.filter(account_id=account).exists():
            FileMapping.objects.create(account_id=account,Date_header_name=Date_column_name,
                                        Amount_header_name=Amount_column_name,
                                        Description_header_name=Description_column_name)
        else:
            update = FileMapping.objects.get(account_id=account)
            update.Date_header_name=Date_column_name
            update.Amount_header_name=Amount_column_name
            update.Description_header_name=Description_column_name
            update.save()
            
        return JsonResponse({'status': 'added'})
    return JsonResponse({'error': 'Invalid method'}, status=405)

# ---------- Drop or upload: several files, account matched, you confirm ----------

UPLOAD_MAX_BYTES = 5 * 1024 * 1024


def _upload_counts(user, account, text, card=None, negative=None):
    """What importing this file into this account would do, plus its columns
    so they can be picked by hand when MoneyNut doesn't recognise them."""
    out = {"rows": None, "new": None, "dup": None, "error": "", "need_mapping": False, "card": None,
           "columns": [], "mapping": None, "negative": None, "mix": None, "fix": 0}
    try:
        rows = importer.read_rows(text)
    except ImportError_ as e:
        return {**out, "error": str(e)}
    out["columns"] = importer.column_info(rows)
    if account is None:
        known = (importer.detect_columns(rows[0].keys()) if rows else None) or importer.detect_headerless(rows)
        return {**out, "need_mapping": known is None}
    try:
        cols, _ = importer.columns_for(account, rows)
        out["mapping"] = _mapping_json(cols)
        parsed, _, saved, out["card"] = importer.load(account, text, card)
    except importer.ColumnsUnknown as e:
        return {**out, "error": str(e), "need_mapping": True}
    except ImportError_ as e:
        return {**out, "error": str(e)}
    if out["card"] == "Credit":
        neg, _ = importer.purchases_negative(parsed, cols, saved.purchases_negative if saved else None, negative)
        shop = [a for d, _, a in parsed if a and not importer.is_card_payment(d)]
        bought = sum(1 for a in shop if (a < 0) == neg)
        out.update(negative=neg, mix={"bought": bought, "refunds": len(shop) - bought},
                   fix=len(importer.to_fix(user, account, parsed, neg)))
    dup = importer.already_in(account, parsed)
    return {**out, "rows": len(parsed), "new": len(parsed) - dup, "dup": dup}


def _mapping_json(cols):
    date_col, desc_col, amount = cols
    if importer.SPLIT in amount:
        out_col, in_col = amount.split(importer.SPLIT)
        return {"date": date_col, "description": desc_col, "split": True, "out": out_col, "in": in_col}
    return {"date": date_col, "description": desc_col, "split": False, "amount": amount}


@login_required
def upload_map(request):
    """Save the columns you picked for a file's account, then recount."""
    if request.method != "POST":
        return JsonResponse({"error": "Invalid method"}, status=405)
    from .models import PendingUpload
    data = json.loads(request.body or "{}")
    pending = get_object_or_404(PendingUpload, user=request.user, id=data.get("id"))
    account = visible_accounts(request.user).filter(id=data.get("account_id")).first()
    if account is None:
        return JsonResponse({"map_error": "Pick the account first."})
    try:
        rows = importer.read_rows(pending.content)
        cols = importer.mapping_from(data.get("mapping") or {}, rows)
        importer.parse_rows(rows, cols, data.get("card") or importer.card_type(account))
    except ImportError_ as e:
        return JsonResponse({"map_error": f"Those columns don't work: {e}"})
    importer.save_mapping(account, cols, FileMapping.objects.filter(account_id=account).first())
    return JsonResponse(_upload_counts(request.user, account, pending.content, data.get("card"), data.get("negative")))


@login_required
def upload_preview(request):
    """Read the dropped files and say which account each one is for. Nothing is saved yet."""
    if request.method != "POST":
        return JsonResponse({"error": "Invalid method"}, status=405)
    user = request.user
    from django.utils import timezone
    from .models import PendingUpload
    PendingUpload.objects.filter(user=user, created__lt=timezone.now() - timedelta(days=1)).delete()
    accounts = list(visible_accounts(user).select_related("Bank").order_by("account_name"))
    files = []
    for f in request.FILES.getlist("files")[:20]:
        item = {"id": None, "name": f.name, "account_id": None, "why": ""}
        if f.size > UPLOAD_MAX_BYTES:
            item.update(error="This file is over 5 MB. Bank statements are much smaller; is it the right file?")
            files.append(item)
            continue
        try:
            text = importer.decode(f.read())
        except ImportError_ as e:
            item.update(error=str(e))
            files.append(item)
            continue
        pending = PendingUpload.objects.create(user=user, filename=f.name[:255], content=text)
        account, why = importer.guess_account(user, accounts, f.name, text)
        item.update(id=pending.id, account_id=account.id if account else None, why=why)
        item.update(_upload_counts(user, account, text))
        files.append(item)
    return JsonResponse({"files": files,
                         "accounts": [{"id": a.id, "name": a.account_name or "(no name)"} for a in accounts]})


@login_required
def upload_check(request):
    """Counts for a file after you pick a different account."""
    if request.method != "POST":
        return JsonResponse({"error": "Invalid method"}, status=405)
    from .models import PendingUpload
    data = json.loads(request.body or "{}")
    pending = get_object_or_404(PendingUpload, user=request.user, id=data.get("id"))
    account = visible_accounts(request.user).filter(id=data.get("account_id")).first()
    return JsonResponse(_upload_counts(request.user, account, pending.content, data.get("card"), data.get("negative")))


@login_required
def upload_confirm(request):
    """Import the confirmed files into the accounts you chose."""
    if request.method != "POST":
        return JsonResponse({"error": "Invalid method"}, status=405)
    from .models import PendingUpload
    user = request.user
    data = json.loads(request.body or "{}")
    results, imported_total, auto_total, fixed_total = [], 0, 0, 0
    for item in data.get("files", []):
        pending = PendingUpload.objects.filter(user=user, id=item.get("id")).first()
        if pending is None:
            results.append({"id": item.get("id"), "error": "This file expired. Drop it again."})
            continue
        account = visible_accounts(user).filter(id=item.get("account_id")).first()
        if account is None:
            results.append({"id": pending.id, "name": pending.filename, "error": "Pick an account."})
            continue
        try:
            parsed, cols, mapping, card = importer.load(account, pending.content, item.get("card"))
            importer.save_mapping(account, cols, mapping)
            negative, fixed = None, 0
            if card == "Credit":
                negative, sure = importer.purchases_negative(
                    parsed, cols, mapping.purchases_negative if mapping else None, item.get("negative"))
                if sure:
                    importer.remember_sign(account, negative)
                fixed = len(importer.to_fix(user, account, parsed, negative))
            imported, auto = importer.save_rows(user, account, parsed, card, negative)
        except ImportError_ as e:
            results.append({"id": pending.id, "name": pending.filename, "error": str(e)})
            continue
        except Exception:
            logger.exception("Upload import failed for user %s", user.pk)
            results.append({"id": pending.id, "name": pending.filename, "error": "Import failed. Nothing was saved from this file."})
            continue
        if item.get("remember"):
            importer.remember(user, pending.filename, account)
        results.append({"id": pending.id, "name": pending.filename, "account": account.account_name,
                        "imported": imported, "auto": auto, "error": ""})
        imported_total += imported
        auto_total += auto
        fixed_total += fixed
        pending.delete()
    return JsonResponse({"results": results, "imported": imported_total, "auto": auto_total, "fixed": fixed_total})


# ---------- Sort unassigned: guesses for every unassigned merchant, you decide ----------

@login_required
def sort_unassigned(request):
    from .services import unassigned_groups
    groups = unassigned_groups(request.user)
    categories = (categories_table.objects.filter(user_id=request.user)
                  .exclude(categories_name__in=RULE_CATEGORIES).order_by('categories_name')
                  .values_list('categories_name', flat=True))
    return render(request, 'trans/sort.html', {
        "groups": groups, "categories": list(categories),
        "total": sum(g["count"] for g in groups)})


@login_required
def sort_apply(request):
    """Put a group of transactions in a category; optionally remember the merchant."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    user = request.user
    data = json.loads(request.body or '{}')
    category = get_object_or_404(categories_table, user_id=user, categories_name=data.get('category'))
    if category.categories_name in RULE_CATEGORIES:
        return JsonResponse({'error': 'Pick a spending category'}, status=400)
    qs = (editable_transactions(user).filter(id__in=_ids(data), IO='expense')
          .filter(category_id__categories_name='unassigned'))
    count = qs.update(category_id=category, main_category_id=category.main_category_id,
                      category_source='manual', needs_review=False, auto_confidence=None, auto_reason='')
    keyword = (data.get('keyword') or '').strip()
    if data.get('remember') and len(keyword) >= 2 and not categorization.objects.filter(
            user_id=user, keyword__iexact=keyword).exists():
        categorization.objects.create(user_id=user, keyword=keyword, category_id=category)
    return JsonResponse({'status': 'updated', 'count': count})
