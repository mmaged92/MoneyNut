from django.shortcuts import get_object_or_404, render, redirect
from django.db.models import Q, Sum
from trans.models import trans
from django.contrib.auth.decorators import login_required
from datetime import datetime, timedelta, date
from dateutil.relativedelta import relativedelta
from budgetapp.jsonresponse import JsonResponse
import json
from .models import SavingTarget, SavingGoal, expectedIncome
from accounts.models import Accounts
from family.models import familyMemebers
from budgetapp.scope import get_scope, visible_accounts, family_for_request
from django.urls import reverse
from . import income_detect
month_dict = {
    1: "January", 2: "February", 3: "March", 4: "April", 5: "May", 6: "June",
    7: "July", 8: "August", 9: "September", 10: "October", 11: "November", 12: "December"
}

years_list = list(range(2025, 2055))

distribution = ['-- Select frequency --','annually','monthly','semi-monthly' ,'bi-weekly']

##################################################Saving###################################################################

def saving_target_insert(user,freq, saving_amount, start_date, date_end, family=None):
    date = start_date
    family_id = family
    if freq == "monthly":
        while(date<=date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            
            if not SavingTarget.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date).exists():
                SavingTarget.objects.create(user_id=user,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date,family_id=family_id)
            date = date + relativedelta(months=1)

    elif freq == "annually":
        while(date<=date_end):
            year = date.year
            month = None                
            if not SavingTarget.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date).exists():
                SavingTarget.objects.create(user_id=user,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date,family_id=family_id)
                                            
            date = date + relativedelta(years=1)

    
    elif freq == "bi-weekly":
        while(date<date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            if not SavingTarget.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date).exists():
                SavingTarget.objects.create(user_id=user,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date,family_id=family_id)
            date = date + timedelta(days=14)
    elif freq == "semi-monthly":
        while(date<date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            if not SavingTarget.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date).exists():
                SavingTarget.objects.create(user_id=user,frequency= freq, month=month,year=year,Saving_target=saving_amount,date=date,family_id=family_id)
            if date.day == 15:
                date = date + relativedelta(months=1)
                date = date.replace(day=1) - timedelta(days=1)
            else:
                date = date + timedelta(days=15)
    else:
        return redirect("saving_monthly_target")
    
    saving_target = SavingTarget.objects.filter(user_id=user, family_id=family)
    return saving_target






@login_required
def saving_monthly_target(request):
    if request.method == "POST":
        freq = request.POST.get('frequency')       
        saving_amount = request.POST.get('amount')
        start_date = request.POST.get('date_start')
        date_end = request.POST.get('date_end')

        if not freq or freq == '--Select frequency--' or not saving_amount or not start_date or not date_end:
            return redirect("saving_monthly_target")
        
        date_format = "%Y-%m-%d"
        date_string= start_date
        start_date = datetime.strptime(date_string, date_format)
        
        date_format = "%Y-%m-%d"
        date_string= date_end
        date_end = datetime.strptime(date_string, date_format)       
        
        saving_target_insert(request.user,freq, saving_amount, start_date, date_end, family=family_for_request(request))
        
        
    if familyMemebers.objects.filter(user_id=request.user).exists():
        isfamily = True
    else:
        isfamily = False
        
    
    
    
    return render(request, 'saving/saving_monthly_target.html',{'frequency':distribution,"isfamily":isfamily})

@login_required
def saving_target_get(request):
    user= request.user
    
    saving_targets = SavingTarget.objects.filter(get_scope(request).sq)
    target_list = []
    
    for target in saving_targets:
          
        target_list.append({'year': target.year, 'month':target.month ,'Saving_target':target.Saving_target, 
                            'frequency':target.frequency, 'saving_target_id':target.id,
                        'date':target.date})            
    return JsonResponse(target_list, safe=False)



@login_required
def freq_get(request):
    return JsonResponse(distribution, safe=False)

@login_required
def delete_saving(request):
    user= request.user
    if request.method == 'DELETE':
        data = json.loads(request.body)
        saving_target_id = data.get('target_id')
        try:
            update = get_object_or_404(SavingTarget.objects.filter(get_scope(request).sq), id=saving_target_id)
            update.delete()
        except:
            for id in saving_target_id:
                update = get_object_or_404(SavingTarget.objects.filter(get_scope(request).sq), id=id)
                update.delete()
        return JsonResponse({'status': 'deleted'})
    return JsonResponse({'error': 'Invalid method'}, status=405)



@login_required
def saving_target_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        saving_target_id = data.get('saving_target_id')
        update = get_object_or_404(SavingTarget.objects.filter(get_scope(request).sq), id=saving_target_id)
        update.Saving_target = newValue
        update.save()
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)

@login_required
def date_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        date= datetime.strptime(newValue, "%Y-%m-%d")
        year = date.year
        month= date.month
        month = month_dict[month]   
        saving_target_id = data.get('saving_target_id')
        update = get_object_or_404(SavingTarget.objects.filter(get_scope(request).sq), id=saving_target_id)
        update.date = newValue
        update.year = year
        update.month = month
        update.save()
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)

@login_required
def freq_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        saving_target_id = data.get('saving_target_id')
        year = data.get('year')

        if newValue not in ('annually', 'monthly', 'semi-monthly', 'bi-weekly'):
            return JsonResponse({'error': 'Unknown frequency'}, status=400)
        update = get_object_or_404(SavingTarget.objects.filter(get_scope(request).sq), id=saving_target_id)
        update.frequency = newValue
        update.save()
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)
##################################################Income###################################################################
def income_insert(user,freq, amount, start_date, date_end, family=None):
    date = start_date

    family_id = family
    if freq == "monthly":
        while(date<=date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            if not expectedIncome.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Expected_income=amount,date=date).exists():
                expectedIncome.objects.create(user_id=user,frequency= freq, month=month,year=year,Expected_income=amount,date=date,family_id=family_id)
            date = date + relativedelta(months=1)

        return redirect("income_view")
    elif freq == "annually":
        while(date<=date_end):
            year = date.year
            month = None
            if not expectedIncome.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Expected_income=amount,date=date).exists():
                expectedIncome.objects.create(user_id=user,frequency= freq, month=month,year=year,Expected_income=amount,date=date,family_id=family_id)
                                            
            date = date + relativedelta(years=1)
        return redirect("income_view")
    elif freq == "bi-weekly":
        while(date<date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            if not expectedIncome.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Expected_income=amount,date=date).exists():
                expectedIncome.objects.create(user_id=user,frequency= freq, month=month,year=year,Expected_income=amount,date=date,family_id=family_id)
            date = date + timedelta(days=14)

        return redirect("income_view")
    elif freq == "semi-monthly":
        while(date<date_end):
            year = date.year
            month = date.month
            month = month_dict[month]
            if not expectedIncome.objects.filter(user_id=user,family_id=family,frequency= freq, month=month,year=year,Expected_income=amount,date=date).exists():
                expectedIncome.objects.create(user_id=user,frequency= freq, month=month,year=year,Expected_income=amount,date=date,family_id=family_id)
            if date.day == 15:
                date = date + relativedelta(months=1)
                date = date.replace(day=1) - timedelta(days=1)
            else:
                date = date + timedelta(days=15)

    else:
        return redirect("income_view")
    






@login_required
def income_view(request):
    if request.method == "POST":
        freq = request.POST.get('frequency')

        saving_amount = request.POST.get('amount')

        start_date = request.POST.get('date_start')

        date_end = request.POST.get('date_end')
        
        if not freq or not saving_amount or not start_date or not date_end:
            return redirect("income_view")
        

        date_format = "%Y-%m-%d"
        date_string= date_end
        date_end = datetime.strptime(date_string, date_format)
        date_end=date_end.replace(day=1)
        
        date_string= start_date
        start_date = datetime.strptime(date_string, date_format)
        start_date=start_date.replace(day=15)
        
        income_insert(request.user,freq, saving_amount, start_date, date_end, family=family_for_request(request))
        return redirect("income_view")
        
    if familyMemebers.objects.filter(user_id=request.user).exists():
        isfamily = True
    else:
        isfamily = False
    return render(request, 'saving/income.html',{'frequency':distribution,"isfamily":isfamily,
                                                 "detected": income_detect.detect(get_scope(request))})


@login_required
def add_detected_income(request):
    """Add the expected-income entries for one (or every) detected recurring income source."""
    if request.method == "POST":
        scope = get_scope(request)
        keys = [request.POST.get("key")] if request.POST.get("key") else [s["key"] for s in income_detect.detect(scope)]
        family = family_for_request(request)
        added = sum(income_detect.add_to_expected(scope, k, family=family) for k in keys)
        return redirect(f"{reverse('income_view')}?added={added}")
    return redirect("income_view")

@login_required
def income_get(request):
    user= request.user
    Incomes = expectedIncome.objects.filter(get_scope(request).sq)
    income_list = []
    
    for income in Incomes:
          
        income_list.append({'year': income.year, 'month':income.month ,'income':income.Expected_income, 
                            'frequency':income.frequency, 'income_id':income.id
                        , 'date':income.date})            
    return JsonResponse(income_list, safe=False)




@login_required
def income_freq_get(request):
    return JsonResponse(distribution, safe=False)

@login_required
def delete_income(request):
    user= request.user
    if request.method == 'DELETE':
        data = json.loads(request.body)
        income_id = data.get('income_id')
        try:
            update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
            update.delete()
        except:
            for id in income_id:
                update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=id)
                update.delete()
        return JsonResponse({'status': 'deleted'})
    return JsonResponse({'error': 'Invalid method'}, status=405)



@login_required
def income_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        income_id = data.get('income_id')
        update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
        update.Expected_income = newValue
        update.save()
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)

@login_required
def income_date_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        date= datetime.strptime(newValue, "%Y-%m-%d")
        year = date.year
        month= date.month
        income_id = data.get('income_id')
        update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
        update.date = newValue
        update.year = year
        update.month = month
        update.save()
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)

@login_required
def income_freq_update(request):
    user= request.user
    if request.method == 'PUT':
        data = json.loads(request.body)
        newValue = data.get('newValue')
        income_id = data.get('income_id')
        year = data.get('year')

        if newValue == 'annually':
            update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
            update.frequency = 'annually'
            update.save()
        elif newValue == 'monthly':
            update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
            update.frequency = 'monthly'
            update.save()
        elif newValue == 'bi-weekly':
            update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
            update.frequency = 'bi-weekly'
            update.save()           
        else:
            update = get_object_or_404(expectedIncome.objects.filter(get_scope(request).sq), id=income_id)
            update.frequency = 'semi-monthly'
            update.save()           
        return JsonResponse({'status':'updated','newValue':newValue})
    return JsonResponse({'error':'Invalid method'}, status = 405)

#######################################Goal############################################

def setSavingGoal(user, goal_name, goal_amount,account_name, due_date,create_date, family=None):
    family_id = family
    if not SavingGoal.objects.filter(user_id=user, family_id=family, Goal_name=goal_name, Goal=goal_amount, due_date=due_date,create_date=create_date,Account=account_name):
        SavingGoal.objects.create(user_id=user, Goal_name=goal_name, Goal=goal_amount, due_date=due_date,create_date=create_date,Account=account_name,family_id=family_id)
        return redirect("goal_view")
    return redirect("goal_view")

def goal_table_get(scope):
    goal_list = []
    goals = SavingGoal.objects.filter(scope.sq)
    for goal in goals:
        goal_list.append({"goal_id":goal.id, "Due_date":goal.due_date, "Goal_target":goal.Goal
                          ,"Goal_name": goal.Goal_name, "Goal_created_on":goal.create_date, "Account":goal.Account.account_name})
    return goal_list

@login_required
def goal_view(request):
    user = request.user
    if request.method == 'POST':
        goal_name = request.POST.get('goal_name')
        goal_amount = request.POST.get('goal_amount')
        due_date = request.POST.get('due_date')
        account_name = request.POST.get('account_name')
        if not goal_name or not goal_amount or not due_date:
            return redirect("goal_view")
        
        
        account = visible_accounts(user).filter(account_name=account_name).first()
        setSavingGoal(user, goal_name, goal_amount,account, due_date,datetime.today(), family=family_for_request(request))
        return redirect("goal_view")
    
    account_list = get_scope(request).accounts()
    
    if familyMemebers.objects.filter(user_id=request.user).exists():
        isfamily = True
    else:
        isfamily = False
    
    
    context ={
        "accounts":account_list,
        "isfamily":isfamily
    }
    return render(request, 'saving/saving_goal.html',context)


@login_required
def goal_get(request):
    return JsonResponse(goal_table_get(get_scope(request)), safe=False)
    
@login_required
def goal_delete(request):
    if request.method == 'DELETE':
        user= request.user
        data = json.loads(request.body)
        goal_id = data.get('goal_id')
        try:
            update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=goal_id)
            update.delete()
        except:
            for id in goal_id:
                update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=id)
                update.delete()
        return JsonResponse({'status': 'deleted'})
    return JsonResponse({'error': 'Invalid method'}, status=405)      

@login_required
def goal_name_update(request):
    if request.method == "PUT":
        user= request.user
        data = json.loads(request.body)
        goal_id = data.get('goal_id')
        newValue = data.get('newValue')
        
        update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=goal_id)
        update.Goal_name = newValue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newValue})
    return JsonResponse({'error': 'Invalid method'}, status=405)      
        
@login_required
def get_accounts(request):   
    user=request.user
    accounts = Accounts.objects.filter(user_id=user)
    account_list = []
    for account in accounts:
        account_list.append(account.account_name)

    return JsonResponse(account_list, safe=False)
    
    
@login_required
def goal_target_update(request):
    if request.method == "PUT":
        user= request.user
        data = json.loads(request.body)
        goal_id = data.get('goal_id')
        newValue = data.get('newValue')
        
        update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=goal_id)
        update.Goal = newValue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newValue})
    return JsonResponse({'error': 'Invalid method'}, status=405)    

@login_required
def goal_account_update(request):
    if request.method == "PUT":
        user= request.user
        data = json.loads(request.body)
        goal_id = data.get('goal_id')
        newValue = data.get('newValue')
        
        new_account_id = Accounts.objects.get(user_id=user,account_name=newValue)
        update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=goal_id)
        update.Account = new_account_id
        update.save()
        return JsonResponse({'status': 'updated','newValue':newValue})
    return JsonResponse({'error': 'Invalid method'}, status=405)    
    
@login_required
def goal_due_date_update(request):
    if request.method == "PUT":
        user= request.user
        data = json.loads(request.body)
        goal_id = data.get('goal_id')
        newValue = data.get('newValue')
        
        update = get_object_or_404(SavingGoal.objects.filter(get_scope(request).sq), id=goal_id)
        update.due_date = newValue
        update.save()
        return JsonResponse({'status': 'updated','newValue':newValue})
    return JsonResponse({'error': 'Invalid method'}, status=405)    



@login_required
def move_family(request):
    """Move selected rows between the personal and the Family budget (POST JSON {ids, family})."""
    import json as _json
    from budgetapp.scope import get_scope as _gs
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    data = _json.loads(request.body or "{}")
    ids = [int(i) for i in data.get('ids', []) if str(i).isdigit()]
    scope = _gs(request)
    if not scope.family:
        return JsonResponse({'error': 'Share an account first to have a Family budget.'}, status=400)
    rows = expectedIncome.objects.filter(scope.sq, id__in=ids)
    if data.get('family'):
        moved = rows.update(family_id=scope.family)
    else:
        # Back to personal: the person moving it becomes its owner.
        moved = rows.update(family_id=None, user_id=request.user)
    return JsonResponse({'moved': moved})
