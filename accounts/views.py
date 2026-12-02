from django.shortcuts import render, redirect
from .models import Accounts, Bank, AccountShare
from . import sharing
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.urls import reverse
from budgetapp.jsonresponse import JsonResponse
import json
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import render
from datetime import datetime, timedelta
from trans.models import trans
from django.db.models import Q, Sum
from accounts.balance import refresh_balances
from family.models import familyMemebers

# Create your views here.

accounts = ['Chequing', 'Saving', 'Credit', 'line of credit', 'cash']

banks_in_canada = [
    "Royal Bank of Canada (RBC)",
    "Toronto-Dominion Bank (TD)",
    "Bank of Nova Scotia (Scotiabank)",
    "Bank of Montreal (BMO)",
    "Canadian Imperial Bank of Commerce (CIBC)",
    "National Bank of Canada",
    "Laurentian Bank of Canada",
    "HSBC Bank Canada (now part of RBC, 2024)",
    "Canadian Western Bank",
    "EQ Bank",
    "Tangerine Bank",
    "Simplii Financial",
    "Desjardins Group",
    "ATB Financial",
    "Manulife Bank of Canada",
    "PC Financial",
    "Wealth One Bank of Canada",
    "First Nations Bank of Canada",
    "Home Trust Company",
    "Bridgewater Bank",
    "Cash"
]



        

@login_required
def add_account(request):
    if request.user.is_authenticated:
            user = request.user
    
    family_id = None  # accounts are shared one by one (AccountShare)

    
    for bank in banks_in_canada:
        if not Bank.objects.filter(user_id = user, Bank=bank).exists():
            Bank.objects.create(user_id = user, Bank=bank,family_id=family_id)
            
    if request.method == "POST":
        account_type = request.POST.get('account_type')
        Bank_name = request.POST.get('Bank_name')
        account_name = request.POST.get('account_name')
        if not account_type or not Bank_name or not account_name:
            return redirect('add_account') 
        
        Bank_id = Bank.objects.get(Bank=Bank_name,user_id=user)
        if account_type == 'Saving' or account_type == 'Chequing':
            account_number = request.POST.get('account_number')
            Starting_balance = request.POST.get('account_balance')
            Starting_balance_date = request.POST.get('account_balance_date')
            if not account_number or not Starting_balance or not Starting_balance_date:
                if not account_number:
                    account_number = ""
                if not Starting_balance:
                    Starting_balance = 0
                if not Starting_balance_date:
                    Starting_balance_date = datetime.today()
            
            Accounts.objects.create(user_id=user,Bank=Bank_id,account_type=account_type,account_name=account_name,account_number=account_number,Starting_balance=Starting_balance, Starting_balance_date=Starting_balance_date,family_id=family_id)
            return redirect('add_account')        
        
        if  account_type == 'cash':
            Starting_balance = request.POST.get('account_balance')
            Starting_balance_date = request.POST.get('account_balance_date')      
            if not Starting_balance or not Starting_balance_date:
                if not Starting_balance:
                    Starting_balance = 0
                if not Starting_balance_date:
                    Starting_balance_date = datetime.today() 
            account_number = ""
            Accounts.objects.create(user_id=user,Bank=Bank_id,account_type=account_type,account_name=account_name, Starting_balance=Starting_balance, Starting_balance_date=Starting_balance_date,family_id=family_id)
            return redirect('add_account')        
             
        if  account_type == 'Credit' or account_type == 'line of credit':    
            account_number = request.POST.get('account_number')
            if not account_number:
                account_number = None
            Starting_balance = 0
            Starting_balance_date = None
            Accounts.objects.create(user_id=user,Bank=Bank_id,account_type=account_type,account_name=account_name,account_number=account_number,Starting_balance=Starting_balance,family_id=family_id)
            return redirect('add_account')             
        
        
    update_account_balance(user)

    Banks = Bank.objects.filter(user_id=user)
    return render(request, 'account/account.html', {
        'Banks': Banks, 'accounts': accounts,
        'my_accounts': Accounts.objects.filter(user_id=user).prefetch_related('shares__member').order_by('account_name'),
        'shared_with_me': AccountShare.objects.filter(member=user, status=AccountShare.ACCEPTED)
                                              .select_related('account', 'owner').order_by('account__account_name'),
        'invitations': sharing.pending_for(user),
        'share_msg': request.session.pop('share_msg', None),
    })


@login_required
def add_bank(request):
    user = request.user
    family_id = None  # accounts are shared one by one (AccountShare)
    if request.method == "POST":
        Bank_new = request.POST.get('Bank_new')
        if not Bank_new:
            return redirect("add_bank")
        if not Bank.objects.filter(user_id = user, Bank=Bank_new):
            Bank.objects.create(user_id = user, Bank=Bank_new,family_id=family_id)
            return redirect('add_bank')  
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
        
    return render(request, 'account/banks.html',{"isfamily":isfamily})


@login_required
def get_banks(request):
    user = request.user
    Banks = Bank.objects.filter(user_id=user)
    bank_list = []
    for bank in Banks:
        bank_list.append({'Bank': bank.Bank, 'Bank_id':bank.id})
    return JsonResponse(bank_list, safe=False)

@login_required
def update_banks(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        Bank_id = data.get('Bank_id')
        update = Bank.objects.get(user_id=user,id=Bank_id)
        update.Bank = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def delete_banks(request):
    user = request.user
    if request.method == 'DELETE':
        data = json.loads(request.body)
        Bank_id = data.get('BanK_id')
        try:
            update = Bank.objects.get(user_id=user,id=Bank_id)
            update.delete()
        except:
            for id in Bank_id:
                update = Bank.objects.get(user_id=user,id=id)
                update.delete()
        return JsonResponse({'status': 'deleted'})
    return JsonResponse({'error': 'Invalid method'}, status=405)   

@login_required
def get_accounts(request):
    user = request.user
    if request.GET.get('view'):
        # Account balances report: follows the Personal / Family view, joint accounts included.
        from budgetapp.scope import get_scope
        scope = get_scope(request)
        update_account_balance(scope)
        accounts = scope.accounts().select_related('Bank', 'user_id')
    else:
        accounts = Accounts.objects.filter(user_id=user)
    accounts_list = []
    for account in accounts:
        accounts_list.append({'Bank':account.Bank.Bank ,'account_type':account.account_type,'account_name':account.account_name,
                              'account_number':account.account_number,'Starting_balance':account.Starting_balance ,'account_balance':account.Balance, 
                              'account_balance_start_date':account.Starting_balance_date,'account_id':account.id})
    return JsonResponse(accounts_list, safe=False)

@login_required

def bank_get(request):
    user = request.user
    Banks = Bank.objects.filter(user_id=user)
    bank_list = []
    for bank in Banks:
        bank_list.append(bank.Bank)
    return JsonResponse(bank_list, safe=False)

@login_required
def accounttype_get(request):
    return JsonResponse(accounts, safe=False)

@login_required
def accountname_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.account_name = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def accounttype_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.account_type = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def accountnumber_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.account_number = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def accountbalancestart_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.Starting_balance = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def accountbalance_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.Balance = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def account_date_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        # newvalue = datetime.strptime(newvalue, "%Y-%m-%dT%H:%M:%S.%fZ")
        # new_date = newvalue.strftime("%Y-%m-%d")
        # print(new_date)
        if newvalue == "" or newvalue == None:
            newvalue = None
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.Starting_balance_date = newvalue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def bank_update(request):
    user = request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newvalue = data.get('newValue')
        account_id = data.get('account_id')
        bankNew = Bank.objects.get(user_id=user,Bank=newvalue)
        update = Accounts.objects.get(user_id=user,id=account_id)
        update.Bank = bankNew
        update.save()
        return JsonResponse({'status': 'updated','newValue':newvalue})
    return JsonResponse({"error":"invalid method"})

@login_required
def delete_accounts(request):
    user = request.user
    if request.method == 'DELETE':
        data = json.loads(request.body)
        target_id = data.get('account_id')
        try:
            update = Accounts.objects.get(user_id=user,id=target_id)
            update.delete()
        except:
            for id in target_id:
                update = Accounts.objects.get(user_id=user,id=id)
                update.delete()
        return JsonResponse({'status': 'deleted'})
    return JsonResponse({'error': 'Invalid method'}, status=405)   

def update_account_balance(user):
    """Total Chequing + Saving balance; ``user`` may be a user or a Personal/Family scope.
    Every transaction on an account counts, whoever uploaded it (joint accounts)."""
    from budgetapp.scope import as_scope
    accounts = as_scope(user).accounts().filter(account_type__in=['Chequing', 'Saving'])
    return refresh_balances(accounts, Q())
         


# ---------- joint accounts (sharing one account with another person)

def _site_url(request):
    return getattr(settings, "SITE_URL", "") or request.build_absolute_uri("/")


def _back(request, message, ok=True):
    request.session['share_msg'] = {"text": message, "ok": ok}
    return redirect('add_account')


@login_required
def share_invite(request):
    if request.method != "POST":
        return redirect('add_account')
    account = get_object_or_404(Accounts, user_id=request.user, id=request.POST.get("account_id") or 0)
    try:
        share = sharing.invite(request.user, account, request.POST.get("email"), _site_url(request))
    except sharing.ShareError as e:
        return _back(request, str(e), ok=False)
    except Exception:
        return _back(request, "The invitation was saved, but the email couldn't be sent. Check email settings, then use Resend.", ok=False)
    return _back(request, f"Invitation sent to {share.email}. {account.account_name} becomes joint once they accept.")


@login_required
def share_resend(request):
    if request.method != "POST":
        return redirect('add_account')
    share = get_object_or_404(AccountShare, owner=request.user, id=request.POST.get("share_id") or 0,
                              status=AccountShare.PENDING)
    try:
        sharing.send_invitation(share, _site_url(request))
    except Exception:
        return _back(request, "The email couldn't be sent. Check email settings and try again.", ok=False)
    return _back(request, f"Invitation sent again to {share.email}.")


@login_required
def share_stop(request):
    """Owner stops sharing / cancels an invite, or the other person leaves."""
    if request.method != "POST":
        return redirect('add_account')
    share = get_object_or_404(AccountShare, id=request.POST.get("share_id") or 0)
    try:
        sharing.stop(share, request.user)
    except sharing.ShareError as e:
        return _back(request, str(e), ok=False)
    return _back(request, f"{share.account.account_name} is no longer shared with {share.email}.")


def share_accept(request, token):
    """Link from the invitation email."""
    share = AccountShare.objects.filter(token=token).select_related('account', 'owner').first()
    if share is None:
        return render(request, "account/share_result.html", {"ok": False, "text": "This invitation link isn't valid any more. Ask for a new one."})
    if not request.user.is_authenticated:
        return redirect(reverse('loginpage') + "?next=" + request.path + "&invite=1")
    try:
        sharing.accept(share, request.user)
    except sharing.ShareError as e:
        return render(request, "account/share_result.html", {"ok": False, "text": str(e)})
    return render(request, "account/share_result.html", {"ok": True, "share": share})


@login_required
def share_accept_here(request):
    """Accept or decline from the Accounts page."""
    if request.method != "POST":
        return redirect('add_account')
    share = get_object_or_404(sharing.pending_for(request.user), id=request.POST.get("share_id") or 0)
    if request.POST.get("decline"):
        share.delete()
        return _back(request, f"Declined {share.account.account_name}.")
    try:
        sharing.accept(share, request.user)
    except sharing.ShareError as e:
        return _back(request, str(e), ok=False)
    return _back(request, f"{share.account.account_name} is now a joint account. Switch to Family at the top to see it with your shared budget.")
