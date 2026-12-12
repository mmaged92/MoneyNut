from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q, Sum
from trans.models import trans
from target.models import budget_target, categories_table, main_category
from django.contrib.auth.decorators import login_required
from datetime import datetime, timedelta, date
from dateutil.relativedelta import relativedelta
from budgetapp.jsonresponse import JsonResponse
from budgetapp.period import selected_period, choose_month, choose_year
from expense import home, insights, reports
from budgetapp.goals import goal_summary, goal_progress
import json
from saving.models import SavingTarget
from accounts.models import Accounts
from accounts.views import update_account_balance
from saving.models import SavingGoal, expectedIncome
from family.models import familyMemebers
from budgetapp.scope import editable_transactions, report_scope

year_list = list(range(2023,2055))

month_list =['January', 'February', 'March','April','May','June','July','August','September','October','November','December']
month_dict = {
    1: "January", 2: "February", 3: "March", 4: "April", 5: "May", 6: "June",
    7: "July", 8: "August", 9: "September", 10: "October", 11: "November", 12: "December"
}
month_dict_add = {
    1: "JAN", 2: "FEB", 3: "MAR", 4: "APR", 5: "MAY", 6: "JUN",
    7: "JUL", 8: "AUG", 9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC"
}
# date_start = datetime(year,month_no,1)
# date_end = date_start + relativedelta(months=1) 



def getMonthlyView(scope, year, month):
    monthly_view=[]   
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)

    categories = scope.categories().exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])
    
    days_month = d_e.day
    for category in categories:
        
        category_spent_total = category_spent_sum(scope,category,d_s,d_e)
            
        category_target_total = category_target_sum(scope,category,d_s,d_e)
        if category.categories_name == 'unassigned':
            Remianing = 0
        else:
            Remianing = category_target_total - category_spent_total
        
        status = budget_status(scope,category,d_s,d_e, days_month)
        if category_spent_total == 0 and category_target_total == 0:
            continue
        monthly_view.append({'category': category.categories_name,'Total_spent': category_spent_total , "Total_Target": category_target_total, "Remianing": round(Remianing,2), "Status": status})

    Total_month_spent = category_spent_sum(scope,None,d_s,d_e)
    
    Total_month_target = category_target_sum(scope,None,d_s,d_e)
    
    month_status = budget_status(scope,None,d_s,d_e, days_month)
    

    Total_ramaining = Total_month_target-Total_month_spent
    
    monthly_view.append({'category': "Monthly Total",'Total_spent': Total_month_spent , "Total_Target": Total_month_target, "Remianing": round(Total_ramaining,2), "Status": month_status})
    return monthly_view

def category_spent_sum(scope,category,d_s,d_e):
    if category == None:
        category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, 
                                                                               IO='expense', 
                                                                             date__range=(d_s,d_e)) & ~Q(category_id__categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])))['total'] or 0  
    else:
        category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='expense', category_id__categories_name=category.categories_name, date__range=(d_s, d_e))))['total']    
    
    if category_spent_total == None:
        category_spent_total = 0
    else:
        category_spent_total = round(category_spent_total,2)
    
    return round(category_spent_total,2)

def category_main_spent_sum(scope,category,d_s,d_e):
    if category == None:
        category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, 
                                                                               IO='expense', 
                                                                             date__range=(d_s,d_e)) & ~Q(category_id__categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])))['total'] or 0  
       
    else:
        category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='expense', main_category_id__category_name=category.category_name, date__range=(d_s, d_e))))['total']    
    if category_spent_total == None:
        category_spent_total = 0
    else:
        category_spent_total = round(category_spent_total,2)
    
    return round(category_spent_total,2)

def spent_day_sum(scope,date):
    # if category == 'Overall':
   
    category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='expense', date=date)))['total'] or 0
    # else:
    #     category = categories_table.objects.get(user_id=scope,categories_name=category)
    #     category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(user_id=scope, IO='expense', category_id=category, date=date)))['total']    
    # if category_spent_total == None:
    #      category_spent_total = 0
    # else:
    #     category_spent_total = round(category_spent_total,2)
    
    return round(category_spent_total,2)    

def category_target_sum(scope,category,d_s,d_e):
    category_target_total = 0
    if category == None:
        category_target_total = budget_target.objects.aggregate(total=Sum('target', filter=Q(scope.bq, date__range=(d_s,d_e))))['total']
    else:    
        category_target_total = budget_target.objects.aggregate(total=Sum('target', filter=Q(scope.bq, category_id__categories_name=category.categories_name,date__range=(d_s,d_e))))['total']
        
    if category_target_total == None:
        category_target_total = 0
         
    return round(category_target_total,2)


def budget_status(scope,category,d_s,d_e, days_month):
    if category == None:
        category = scope.categories().exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])
        spent_total =  category_spent_sum(scope,None,d_s,d_e)
        target_total =  category_target_sum(scope,None,d_s,d_e)
        category = ""
        if spent_total == None:
            spent_total = 0
        if target_total == None:
            target_total = 0
            
        target_No_FF_total =  budget_target.objects.aggregate(total=Sum('target', filter=Q(scope.bq, category_id__Fixed_fees=False,date__range=(d_s,d_e))))['total'] or 0
        spent_FF_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, category_id__Fixed_fees=False, IO='expense', date__range=(d_s, d_e))))['total'] or 0

        if datetime.today() <= d_e:
            days = datetime.today().day 
        else:
            days = d_e.day
        
        if spent_total > target_total:
            status = 'Over Budget'
        elif spent_total == target_total:
            status = 'On Budget' 
        elif spent_total < target_total:
            status = 'Under Budget' 
            if ((spent_FF_total/int(days))  > (target_No_FF_total/days_month) ) and days != d_e.day :
                status = 'Over Spending'

    else:
        spent_total =  category_spent_sum(scope,category,d_s,d_e)
        target_total = category_target_sum(scope,category,d_s,d_e)
        category= category.categories_name
        if spent_total == None:
            spent_total = 0
        if target_total == None:
            target_total = 0


        if datetime.today() <= d_e:
            days = datetime.today().day 
        else:
            days = d_e.day
        
        if spent_total > target_total:
            status = 'Over Budget'
        elif spent_total == target_total:
            status = 'On Budget' 
        elif spent_total < target_total:
            status = 'Under Budget' 
            if ((spent_total/int(days))  > (target_total/days_month) ) and days != d_e.day :
                status = 'Over Spending'


    return status

def category_spent_pichart(scope, year, month):
    category_spent=[]   
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    categories = scope.main_categories().exclude(category_name__in=['income','transfer','credit card payment','cashback'])
    Total_month_spent = category_main_spent_sum(scope,None,d_s,d_e)
    
    if Total_month_spent == 0:
        return []
    
    for category in categories:   
        category_month_spent_total = round(category_main_spent_sum(scope,category,d_s,d_e)*100/Total_month_spent,2)
        category_spent.append({'y': category_month_spent_total, 'name': category.category_name})
    return category_spent

def category_pent_bar(scope, year, month):
    category_spent=[]   
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    categories = scope.main_categories().exclude(category_name__in=['income','transfer','credit card payment','cashback'])
    Total_month_spent = category_main_spent_sum(scope,None,d_s,d_e)
    
    if Total_month_spent == 0:
        return []
    for category in categories:   
        category_month_spent_total = round(category_main_spent_sum(scope,category,d_s,d_e),2)
        category_spent.append({'label': category.category_name,'y': category_month_spent_total })
    return category_spent 
    
def category_spent_bar_daily(scope, year, month, kind=None, ident=None):
    """Spending per day of the month; all spending, or one group/category."""
    first = date(year, month_list.index(month) + 1, 1)
    last = first + relativedelta(months=1) - timedelta(days=1)
    qs = trans.objects.filter(scope.tq, IO='expense', date__range=(first, last))
    if kind in ('group', 'category'):
        field = 'category_id' if kind == 'category' else 'main_category_id'
        if not ident:
            qs = qs.filter(**{f"{field}__isnull": True})
        elif kind == 'category':
            name = scope.categories().filter(id=ident).values_list('categories_name', flat=True).first()
            qs = qs.filter(category_id__categories_name=name)
        else:
            name = scope.main_categories().filter(id=ident).values_list('category_name', flat=True).first()
            qs = qs.filter(main_category_id__category_name=name)
    per_day = {r['date']: r['total'] for r in qs.values('date').annotate(total=Sum('amount'))}
    out, day = [], first
    while day <= last:
        out.append({'y': round(per_day.get(day, 0), 2), 'label': day.strftime("%b/%d")})
        day += timedelta(days=1)
    return out


def income_calc(scope,d_s,d_e):
    income = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='income' ,date__range=(d_s, d_e))))['total'] or 0
    transfer_in = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='transfer-in' ,date__range=(d_s, d_e))))['total'] or 0
    transfer_out = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, IO='transfer-out' ,date__range=(d_s, d_e))))['total'] or 0
    income = income + transfer_in - transfer_out
    return income

def target_saving_calc(scope,d_s,d_e):
    return SavingTarget.objects.aggregate(total=Sum('Saving_target',filter=Q(scope.sq, date__range=(d_s, d_e))))['total']

def spentVstargetCalc(scope, year, month):
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    target = category_target_sum(scope,None,d_s,d_e)
    actual_spent = category_spent_sum(scope,None,d_s,d_e)
    
    return [{"y": target, "label":"Target"} , {"y": actual_spent, "label":"Actual Spent" }]


def incomeVsspentCalc(scope, year, month):
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    income = income_calc(scope,d_s,d_e)
    actual_spent = category_spent_sum(scope,None,d_s,d_e)
    return [{"y": income, "label":"Income"} , {"y": actual_spent, "label":"Actual Spent" }]


def savingVstargetCalc(scope, year, month):
    month_no = next(int(n) for n, m in month_dict.items() if m == month)
    d_s = datetime(year,month_no,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    income = income_calc(scope,d_s,d_e)
    actual_spent = category_spent_sum(scope,None,d_s,d_e)
    actual_saving = income - actual_spent
    if actual_saving <0:
        actual_saving = 0
    target_saving = target_saving_calc(scope,d_s,d_e)
    return [{"y": target_saving, "label":"Target"} , {"y": actual_saving, "label":"Actual Saving" }]

def get_target_calc(scope, year, month):
    return reports.annual_target(scope, year)


def get_actual_calc(scope, year, month):
    return reports.annual_actual(scope, year)



def _picked(scope, kind, ident):
    """Filters for one category or group picked on a chart (matched by name), or None for the total."""
    if kind == 'category':
        name = scope.categories().filter(id=ident).values_list('categories_name', flat=True).first()
        if name:
            return Q(category_id__categories_name=name), Q(category_id__categories_name=name)
    elif kind == 'group':
        name = scope.main_categories().filter(id=ident).values_list('category_name', flat=True).first()
        if name:
            return Q(main_category_id__category_name=name), Q(category_id__main_category_id__category_name=name)
    return None


def annual_choices(scope, year):
    """Categories and groups with spending or a target in ``year``, for the chart picker."""
    start, end = date(year, 1, 1), date(year, 12, 31)
    spent = (trans.objects.filter(scope.tq, IO='expense', date__range=(start, end))
             .exclude(category_id__categories_name__in=NOT_SPENDING))
    cat_names = set(spent.values_list('category_id__categories_name', flat=True))
    cat_names |= set(budget_target.objects.filter(scope.bq, year=year).values_list('category_id__categories_name', flat=True))
    group_names = set(spent.values_list('main_category_id__category_name', flat=True))
    group_names |= set(budget_target.objects.filter(scope.bq, year=year)
                       .values_list('category_id__main_category_id__category_name', flat=True))
    cats = [{"id": c.id, "label": c.categories_name, "kind": "category"}
            for c in scope.categories().order_by('categories_name') if c.categories_name in cat_names]
    groups = [{"id": g.id, "label": g.category_name, "kind": "group"}
              for g in scope.main_categories().order_by('category_name') if g.category_name in group_names]
    return {"categories": cats, "groups": groups}


def annual_spentCalc(scope, year, month, kind=None, ident=None):
    actual_list = []
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1)
        month_title = month_dict_add[month_no]
        picked = _picked(scope, kind, ident) if kind else None
        if picked:
            actual_spent = round(trans.objects.filter(scope.tq, picked[0], IO='expense', date__range=(d_s, d_e))
                                 .aggregate(t=Sum('amount'))['t'] or 0, 2)
        else:
            actual_spent = category_spent_sum(scope,None,d_s,d_e)
        actual_list.append({"label": month_title, "y":actual_spent})
    return actual_list


def annual_targetCalc(scope, year, month, kind=None, ident=None):
    target_list = []
    for month_no in range(1,13):
        month = month_dict[month_no]
        month_title = month_dict_add[month_no]
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1)
        picked = _picked(scope, kind, ident) if kind else None
        if picked:
            target = round(budget_target.objects.filter(scope.bq, picked[1], date__range=(d_s, d_e))
                           .aggregate(t=Sum('target'))['t'] or 0, 2)
        else:
            target = category_target_sum(scope,None,d_s,d_e)
        target_list.append({"label": month_title, "y":target})
    return target_list  

def annual_incomeCalc(scope, year, month):
    income_list = []
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1)
        month_title = month_dict_add[month_no]
        income = income_calc(scope,d_s,d_e)
        income_list.append({"label":month_title, "y": income} )
    return income_list

def annual_saving_targetCalc(scope, year, month):
    saving_target_list = []
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1)
        month_title = month_dict_add[month_no]
        target_saving = target_saving_calc(scope,d_s,d_e)
        saving_target_list.append({"label":month_title, "y": target_saving} )       
    return saving_target_list

def annual_savingCalc(scope, year, month):
    saving_list = []
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1)
        month_title = month_dict_add[month_no]
        income = income_calc(scope,d_s,d_e) or 0
        actual_spent = category_spent_sum(scope,None,d_s,d_e) or 0 
        actual_saving = income - actual_spent
        if actual_saving <0:
            actual_saving = 0
        saving_list.append({"label": month_title, "y": actual_saving} )    
    return saving_list

def monthly_balance_tracker(scope, year, month):
    return reports.balance_by_month(scope, year)


def annual_balance_trackCalc(scope, year, month):

    account__balance_list = []
    balances = monthly_balance_tracker(scope, year, month)
    month_no = 1
    for month_no in range(1,13):
        month_title = month_dict_add[month_no]
        accounts_balance = balances[month_no-1][month_title]
        # if month_no == 1:
        #     d_s = datetime(year,1,1)
        #     accounts = Accounts.objects.filter(user_id=scope, account_type__in = ['Chequing','Saving'])
        #     balance = 0
        #     for account in accounts:  
                
        #         income = trans.objects.aggregate(total=Sum('amount', filter=Q(user_id=scope, Accounts_id =account, IO ='income',
        #                                                                             date__lt=d_s)))['total'] or 0
        #         transfer_in = trans.objects.aggregate(total=Sum('amount', filter=Q(user_id=scope, Accounts_id =account,
        #                                                                                 IO='transfer-in', 
        #                                                                                 date__lt=d_s)))['total'] or 0
        #         transfer_out = trans.objects.aggregate(total=Sum('amount', filter=Q(user_id=scope, Accounts_id =account,
        #                                                                                     IO='transfer-out',
        #                                                                                     date__lt=d_s)))['total'] or 0
                
        #         expense = trans.objects.aggregate(total=Sum('amount', filter=Q(user_id=scope, Accounts_id =account,
        #                                                                             IO='expense', 
        #                                                                             date__lt=d_s)))['total'] or 0
        #         balance = balance + income + transfer_in - transfer_out - expense 

            
        #     previous_balance = balance
            
            
        # else:
        #     month_no_prev = month_no -1
        #     month_title_prev = month_dict_add[month_no_prev]
        #     previous_balance = balances[month_no_prev-1][month_title_prev]
        #     # print("previous", month_no_prev, month_title_prev, previous_balance)   
         
        
        if month_no == 1: 
            Variance = accounts_balance
        else:
            month_no_prev = month_no -1
            month_title_prev = month_dict_add[month_no_prev]
            previous_balance = balances[month_no_prev-1][month_title_prev]
            Variance = accounts_balance - previous_balance
            
        # print(month_title,Variance,accounts_balance,previous_balance)  

        account__balance_list.append({"label": month_title, "y": round(Variance,2)} )    
    account__balance_list.append({"label": "Net Balance", "isCumulativeSum": True} ) 
     
    return account__balance_list

def monthly_balance_trackCalc(scope, year, month):
    return reports.daily_balance(scope, year, month_list.index(month) + 1)


def total_spent_calc(scope,year,month_no):
    d_s = datetime(year,month_no,1)  
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    expense = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, 
                                                                               IO='expense', 
                                                                             date__range=(d_s,d_e)) & ~Q(category_id__categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])))['total'] or 0
    sympol = "$"  
    return f"{expense:,.2f}{sympol}"

def current_balance_calc_dashboard(scope):
    """Bank accounts + TFSA + RRSP (see invest.calc.dashboard_parts)."""
    from invest.calc import dashboard_parts
    return f"{dashboard_parts(scope)['total']:,.2f}$"

def fixed_fees_remaining_calc(scope,year, month_no):
    d_s = datetime(year,month_no,1)  
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    categories = scope.categories().filter(Fixed_fees=True)
    date_today = datetime.today() 
    year = date_today.year
    month = date_today.month
    day = date_today.day
    date_today = datetime(year,month,day) 
    fixed_fees_remaining = 0
    for category in categories:
        category_spent_total = trans.objects.aggregate(total=Sum('amount', filter=Q(scope.tq, date__range=(d_s, d_e),category_id__categories_name=category.categories_name)))['total'] or 0
        # category_target = budget_target.objects.aggregate(total=Sum('target',filter=Q(user_id=scope,category_id=category,date__range=(d_s, d_e))))['total'] or 0 
        if date_today < d_e or category_spent_total== 0:
            fixed_fees_remaining +=budget_target.objects.aggregate(total=Sum('target',filter=Q(scope.bq, category_id__categories_name=category.categories_name,date__range=(date_today, d_e))))['total'] or 0 
    sympol = "$"  
    return f"{fixed_fees_remaining:,.2f}{sympol}"


def this_month_status_calc(scope,year,month_no):
    
    d_s = datetime(year,month_no,1)  
    d_e = d_s +relativedelta(months=1) - timedelta(days=1)
    month = month_dict[month_no]
    days_month = d_e.day
    
    status = budget_status(scope,None,d_s,d_e, days_month)
    
    return status

def spent_trend(scope, date):
    """Cumulative spending for each day of this month (one query)."""
    first = date.replace(day=1)
    last = first + relativedelta(months=1) - timedelta(days=1)
    qs = (trans.objects.filter(scope.tq, IO='expense', date__range=(first, last))
          .exclude(category_id__categories_name__in=['credit card payment', 'refund or cashback', 'transfer', 'income']))
    per_day = {r['date']: r['total'] for r in qs.values('date').annotate(total=Sum('amount'))}
    spent_list, running, day = [], 0, first
    while day <= last:
        running += per_day.get(day, 0)
        spent_list.append({"y": round(running, 2) if day <= date else "", "label": day.strftime("%b/%d")})
        day += timedelta(days=1)
    return spent_list


def this_month_spent_percentage_calc(scope,date):
    
    category_spent=[]   

    year = date.year
    month = date.month
    d_s = datetime(year,month,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    
    categories = scope.main_categories().exclude(category_name__in=['income','transfer','credit card payment','cashback'])
    Total_month_spent = category_main_spent_sum(scope,None,d_s,d_e)
    
    if Total_month_spent == 0:
        return []
    
    for category in categories:   
        category_month_spent_total = round(category_main_spent_sum(scope,category,d_s,d_e)*100/Total_month_spent,2)
        category_spent.append({'y': category_month_spent_total, 'label': category.category_name})
        
    return category_spent

def this_month_spent_sub_category_calc(scope,date):
    
    category_spent=[]   

    year = date.year
    month = date.month
    d_s = datetime(year,month,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    
    categories = scope.categories().exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income','unassigned'])  
    Total_month_spent = category_spent_sum(scope,None,d_s,d_e)
    
    if Total_month_spent == 0:
        return []
    
    for category in categories:   
        category_month_spent_total = round(category_spent_sum(scope,category,d_s,d_e),2)
        category_month_target_total = round(category_target_sum(scope,category,d_s,d_e),2)
        if category_month_spent_total ==0 and category_month_target_total ==0:
            continue
        category_spent.append({'y': category_month_spent_total, 'label': category.categories_name})
        
    return category_spent

def this_month_trans_calc(scope,date):
    Trans_list=[]   
    year = date.year
    month = date.month
    d_s = datetime(year,month,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)   
    
    Transactions = trans.objects.filter(scope.tq, date__range=(d_s,d_e))
    for transaction in Transactions:
        Trans_list.append({"Date":transaction.date,"Description":transaction.description,"Amount":transaction.amount
                            ,"Category":transaction.category_id.categories_name,"In/Out":transaction.IO})   
    return Trans_list

def this_month_target_calc(scope,data_input):
    category_target=[]   

    year = data_input.year
    month = data_input.month
    d_s = datetime(year,month,1)
    d_e = d_s + relativedelta(months=1) - timedelta(days=1)
    
    categories = scope.categories().exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income','refund or cashback','transfer','income','unassigned'])    
    
    for category in categories:   
        category_month_spent_total = round(category_spent_sum(scope,category,d_s,d_e),2)
        category_month_target_total = round(category_target_sum(scope,category,d_s,d_e),2)
        remaining = category_month_target_total - category_month_spent_total
        if remaining < 0:
            remaining = 0
        if category_month_spent_total ==0 and category_month_target_total ==0:
            continue
        category_target.append({'y': remaining, 'label': category.categories_name})
    return  category_target

# def this_month_spent_sub_category_percentage_inverse_calc(user,date):
#     # spent_categories= this_month_spent_sub_category_percentage_calc(user,date)
#     spent_categories_Target = []
#     spent_categories= this_month_spent_sub_category_percentage_calc(user,date)
#     target = this_month_target_calc(user,date)
#     for spent_category in spent_categories:
#     #     spent_categories_inverse_list.append({"y":100-spent_category['y'],"label":spent_category['label']})
#     return spent_categories_Target

# Create your views here.
@login_required
def monthly_view(request):
    user = request.user
    year = date.today().year
    month_no = date.today().month
    month = month_dict[month_no]
    year, month = choose_month(request)
    
    # categories = categories_table.objects.filter(user_id=user).exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])
    # category_list = ["Overall"]
    # for category in categories:
    #     category_list.append(category.categories_name)
    # selected_category = request.session.get("selected_category", "Overall")
    
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    
    
    context = {
        'years': year_list,
        'months':month_list,
        "selected_year": year,
        "selected_month": month,
        'Month':month,
        # "categories":category_list,
        # "selected_category":selected_category,
        "isfamily":isfamily
    }  
    
    return render(request, 'expense/monthly.html',  context)


def Expected_income_calc(scope, year, month):
    Expected_income_list =[]      
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1) 
        month_title = month_dict_add[month_no]
        Expected_income = expectedIncome.objects.aggregate(total=Sum('Expected_income', filter=Q(scope.sq, date__range=(d_s,d_e))))['total'] or 0
        
        Expected_income_list.append({"label": month_title, "y": round(Expected_income,2)} )    
     
    return Expected_income_list
    


def Expected_Saving_calc(scope, year, month):
    Expected_saving_list =[]   
    for month_no in range(1,13):
        d_s = datetime(year,month_no,1)
        d_e = d_s + relativedelta(months=1) - timedelta(days=1) 
        month_title = month_dict_add[month_no]
        target = category_target_sum(scope,None,d_s,d_e)
        Expected_income = expectedIncome.objects.aggregate(total=Sum('Expected_income', filter=Q(scope.sq, date__range=(d_s,d_e))))['total'] or 0
        Expected_saving = Expected_income - target
        if Expected_saving <0:
            Expected_saving = 0
        Expected_saving_list.append({"label": month_title, "y": round(Expected_saving,2)}) 
    return Expected_saving_list




@login_required
def monthly_get(request):    
    return JsonResponse(getMonthlyView(report_scope(request), *selected_period(request)), safe=False)

@login_required
def category_spent(request):    
    return JsonResponse(category_spent_pichart(report_scope(request), *selected_period(request)), safe=False)

@login_required
def category_spent_amounts(request):    
    return JsonResponse(category_pent_bar(report_scope(request), *selected_period(request)), safe=False)

@login_required
def category_spent_daily(request):
    try:
        ident = int(request.GET.get('id') or 0)
    except ValueError:
        ident = 0
    return JsonResponse(category_spent_bar_daily(report_scope(request), *selected_period(request),
                                                 request.GET.get('kind'), ident), safe=False)
      
@login_required
def annual_target_view(request):
    user = request.user

    year = date.today().year
    year = choose_year(request)
    
    categories = categories_table.objects.filter(user_id=user).exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])
    category_list = ["Overall"]
    for category in categories:
        category_list.append(category.categories_name)
    selected_category = request.session.get("selected_category", "Overall")
    
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    
    context = {
        'years': year_list,
        "selected_year": year,
        "categories":category_list,
        "selected_category":selected_category,
        "isfamily":isfamily
    }  
    return render(request, 'expense/annually_target.html', context)

@login_required
def annual_get_target(request):
    return JsonResponse(get_target_calc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def category_get_view(request):
    category_view ='Overall'
    if request.method=="POST":
        data = json.loads(request.body)
        category_view = data.get('category_view')
        request.session["selected_category"] = category_view
        return JsonResponse({'status': 'success'})
    else:
        category_view =  request.session.get("selected_category","Overall")
        return JsonResponse({'selected_category': category_view})

@login_required
def spentvstarget(request):
    return JsonResponse(spentVstargetCalc(report_scope(request), *selected_period(request)), safe=False)
    
    
@login_required
def incomevsspent(request):
    return JsonResponse(incomeVsspentCalc(report_scope(request), *selected_period(request)), safe=False)
    
    
@login_required
def savingvstarget(request):
    return JsonResponse(savingVstargetCalc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def annual_actual_view(request):
    user = request.user
    year = date.today().year
    year = choose_year(request)
    
    categories = categories_table.objects.filter(user_id=user).exclude(categories_name__in=['credit card payment', 'refund or cashback','transfer','income'])
    category_list = ["Overall"]
    for category in categories:
        category_list.append(category.categories_name)
    selected_category = request.session.get("selected_category", "Overall")
    
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    
    
    context = {
        'years': year_list,
        "selected_year": year,
        "categories":category_list,
        "selected_category":selected_category,
        "isfamily":isfamily
    }  
    return render(request, 'expense/annually_actual.html', context)

@login_required
def annual_get_actual(request):
    return JsonResponse(get_actual_calc(report_scope(request), *selected_period(request)), safe=False)

def _kind_id(request):
    kind = request.GET.get('kind') if request.GET.get('kind') in ('category', 'group') else None
    try:
        ident = int(request.GET.get('id') or 0)
    except ValueError:
        ident = 0
    return kind, ident


@login_required
def annual_spent(request):
    scope = report_scope(request)
    if request.GET.get('choices'):
        year, _ = selected_period(request)
        return JsonResponse(annual_choices(scope, year))
    return JsonResponse(annual_spentCalc(scope, *selected_period(request), *_kind_id(request)), safe=False)
    
    
@login_required
def annual_target(request):
    return JsonResponse(annual_targetCalc(report_scope(request), *selected_period(request), *_kind_id(request)), safe=False)
    
    
@login_required
def annual_income(request):
    return JsonResponse(annual_incomeCalc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def annual_saving_target(request):
    return JsonResponse(annual_saving_targetCalc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def annual_saving(request):
    return JsonResponse(annual_savingCalc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def balance_track_annual(request):
    return JsonResponse(annual_balance_trackCalc(report_scope(request), *selected_period(request)), safe=False)
@login_required
def balance_track_monthly(request):
    return JsonResponse(monthly_balance_trackCalc(report_scope(request), *selected_period(request)), safe=False)

def setup_steps(user):
    """Getting-started checklist; empty once everything is done or the user closed it."""
    from django.urls import reverse
    from userprofile.models import UserProfile
    if UserProfile.objects.filter(user_id=user, hide_setup_checklist=True).exists():
        return []
    steps = [
        ("Add a bank and an account", Accounts.objects.filter(user_id=user).exists(), reverse('add_account')),
        ("Upload a bank statement (CSV) or add a transaction", trans.objects.filter(user_id=user).exists(), reverse('trans_page')),
        ("Set a monthly budget", budget_target.objects.filter(user_id=user).exists(), reverse('target_insert')),
        ("Set expected income", expectedIncome.objects.filter(user_id=user).exists(), reverse('income_view')),
    ]
    if all(done for _, done, _ in steps):
        return []
    return [{"label": label, "done": done, "url": url} for label, done, url in steps]


@login_required
def dashboard_view(request):
    user=request.user
    scope = report_scope(request)
    month_no = date.today().month
    month= month_dict[month_no]
    user_name = request.user.first_name
    today_date= date.today()
    displayDate = today_date.strftime("%d %b, %Y")
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    context ={
        "user_name" : user_name,
        "displayDate":displayDate,
        "month":month,
        "isfamily": isfamily,
        "needs_review": scope.transactions().filter(needs_review=True).count(),
        "setup_steps": [] if scope.is_family else setup_steps(user),
        "bills_week": insights.upcoming_bills(scope, days=7),
        "unusual": scope.transactions().filter(alert_level='warn', alert_cleared=False).count(),
        "prev_month": month_dict[12 if month_no == 1 else month_no - 1],
        "prev_year": today_date.year - 1 if month_no == 1 else today_date.year,
        "unsorted": editable_transactions(user).filter(IO='expense', category_id__categories_name='unassigned').count(),
        "home": home.month_budget(scope, today_date),
        "next_bills": insights.upcoming_bills(scope, days=30)[:5],
    }
    context["balance_parts"] = _balance_parts(scope)
    context["stash"] = home.stash(context["balance_parts"])
    return render(request,"expense/dashboard.html",context)


def _balance_parts(scope):
    from invest.calc import dashboard_parts
    return dashboard_parts(scope)

@login_required
def total_spent(request):
    year = date.today().year
    month_no = date.today().month
    return JsonResponse(total_spent_calc(report_scope(request),year,month_no), safe=False)



@login_required
def current_balance(request):
    return JsonResponse(current_balance_calc_dashboard(report_scope(request)), safe=False)

@login_required
def fixed_fees_remaining(request):
    year = date.today().year
    month_no = date.today().month
    return JsonResponse(fixed_fees_remaining_calc(report_scope(request),year,month_no), safe=False)


@login_required
def this_month_status(request):
    year = date.today().year
    month_no = date.today().month
    return JsonResponse(this_month_status_calc(report_scope(request),year,month_no), safe=False)

@login_required
def this_month_spent_trend(request):
    return JsonResponse(spent_trend(report_scope(request), date.today()), safe=False)

@login_required
def this_month_spent_percentage(request):
    return JsonResponse(this_month_spent_percentage_calc(report_scope(request),date.today()), safe=False)


@login_required
def this_month_trans(request):
    return JsonResponse(this_month_trans_calc(report_scope(request),date.today()), safe=False)

@login_required
def this_month_spent_percentage_inverse(request):
    return JsonResponse(this_month_target_calc(report_scope(request),date.today()), safe=False)

@login_required
def this_month_spent_sub_categ_percentage(request):
    return JsonResponse(this_month_spent_sub_category_calc(report_scope(request),date.today()), safe=False)

@login_required
def Expected_income_get(request):
    return JsonResponse(Expected_income_calc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def Expected_Saving_get(request):
    return JsonResponse(Expected_Saving_calc(report_scope(request), *selected_period(request)), safe=False)

@login_required
def Saving_goal(request):
    user =request.user
    scope = report_scope(request)
    savings = SavingGoal.objects.filter(scope.sq)
    today_date= date.today()
    displayDate = today_date.strftime("%d %b, %Y")
    goal_target = 0
    goal_due_date = ""
    Remaining = 0
    status = ""
    account_current_balance = 0
    goal_name = ""
    
    goal = None
    if request.method == 'POST':
        Goal_id = request.POST.get('Saving_goal')
        if not Goal_id:
            return redirect('Saving_goal')
        goal = get_object_or_404(SavingGoal.objects.filter(scope.sq), id=Goal_id)
    else:
        # Open the goal looked at last time, or the first one, instead of a blank page.
        goal = (savings.filter(id=request.session.get('selected_goal_id') or 0).first()
                or savings.order_by('due_date', 'id').first())
    if goal is not None:
        request.session['selected_goal_id'] = str(goal.id)
        goal_name = goal.Goal_name
        goal_target = goal.Goal
        goal_due_date = goal.due_date
        goal_created_on = goal.create_date
        goal_target = goal_target or 0
        account_current_balance, Remaining, status = goal_summary(goal, today_date)
    sympol = "$" 
    
    if familyMemebers.objects.filter(user_id=user).exists():
        isfamily = True
    else:
        isfamily = False
    
    
    context={
        "Goal_name": goal_name,
        "savings": savings,
        "selected_goal": goal,
        "today_date":displayDate,
        "target": f"{goal_target:,.2f}{sympol}",
        "current_balance": f"{account_current_balance:,.2f}{sympol}",
        "duedate":goal_due_date,
        "remaining": f"{Remaining:,.2f}{sympol}",
        "status" : status,
        "isfamily":isfamily
    }
    return render(request,"expense/savingGoal_view.html",context)

@login_required
def saving_goal_progress(request):
    return JsonResponse(saving_goal_progresscalc(report_scope(request), request.session.get('selected_goal_id')),safe=False)


def saving_goal_progresscalc(scope, goal_id):
    if not goal_id:
        return []
    goal = SavingGoal.objects.filter(scope.sq, id=goal_id).first()
    return goal_progress(goal) if goal else []

    
def Target_status(goal_due_date,today_date,goal_created_on,Remaining,goal_target):
    if Remaining == 0:
        target_status = "Goal Complete"
    else:
        days_to_target = (goal_due_date - goal_created_on).days 
        days_to_ramaining = (goal_due_date - today_date).days
        if Remaining/days_to_ramaining > goal_target/days_to_target:
            target_status = "Not on Track"
        else:
            target_status = "On Track"
    
    return target_status

@login_required
def accounts_view(request):
    return render(request,"expense/account_view.html")


@login_required
def insights_view(request):
    user = request.user
    scope = report_scope(request)
    bills = insights.upcoming_bills(scope, days=30)
    context = {
        "bills": bills,
        "bills_total": round(sum(b["typical_amount"] for b in bills), 2),
        "vs_usual": insights.spending_vs_usual(scope)[:12],
        "trend": insights.balance_trend(scope),
        "forecast": insights.month_forecast(scope),
        "isfamily": familyMemebers.objects.filter(user_id=user).exists(),
    }
    return render(request, "expense/insights.html", context)


NOT_SPENDING = ['credit card payment', 'refund or cashback', 'transfer', 'income']


def _month_range(request):
    """This month, or the month picked on the monthly report when ?period=selected."""
    if request.GET.get('period') == 'selected':
        year, month = selected_period(request)
        first = date(year, month_list.index(month) + 1, 1)
    else:
        first = date.today().replace(day=1)
    return first, first + relativedelta(months=1) - timedelta(days=1)


def _month_spending(request):
    first, last = _month_range(request)
    return (report_scope(request).transactions().filter(IO='expense', date__range=(first, last))
            .exclude(category_id__categories_name__in=NOT_SPENDING))


@login_required
def spent_breakdown(request):
    """This month's spending per group (main category) or per category, in dollars, biggest first."""
    by = 'category' if request.GET.get('by') == 'category' else 'group'
    field = 'category_id' if by == 'category' else 'main_category_id'
    name = 'category_id__categories_name' if by == 'category' else 'main_category_id__category_name'
    # Grouped by name: joint-account transactions carry the other person's category rows.
    rows = (_month_spending(request).values(name).annotate(total=Sum('amount')).order_by('-total'))
    scope = report_scope(request)
    mine = ({c.categories_name: c.id for c in scope.categories()} if by == 'category'
            else {c.category_name: c.id for c in scope.main_categories()})
    data = [{"label": r[name] or "unassigned", "y": round(float(r['total']), 2),
             "id": mine.get(r[name], 0) if r[name] else 0, "kind": by}
            for r in rows if r['total']]
    return JsonResponse(data, safe=False)


@login_required
def slice_transactions(request):
    """Transactions behind one slice of the dashboard donut."""
    kind = 'category' if request.GET.get('kind') == 'category' else 'group'
    field = 'category_id' if kind == 'category' else 'main_category_id'
    try:
        ident = int(request.GET.get('id') or 0)
    except ValueError:
        return JsonResponse({'error': 'Bad id'}, status=400)
    qs = _month_spending(request)
    scope = report_scope(request)
    if ident == 0:
        qs = qs.filter(**{f"{field}__isnull": True})
    elif kind == 'category':
        qs = qs.filter(category_id__categories_name=scope.categories().filter(id=ident).values_list('categories_name', flat=True).first())
    else:
        qs = qs.filter(main_category_id__category_name=scope.main_categories().filter(id=ident).values_list('category_name', flat=True).first())
    rows = [{"date": t.date, "description": t.description, "amount": t.amount,
             "category": t.category_id.categories_name if t.category_id else "unassigned",
             "needs_review": t.needs_review}
            for t in qs.select_related('category_id').order_by('-date', '-id')]
    first, _ = _month_range(request)
    return JsonResponse({"rows": rows, "total": round(sum(float(r["amount"]) for r in rows), 2),
                         "month": first.strftime("%B %Y")})


@login_required
def hide_setup_checklist(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    from userprofile.models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user_id=request.user)
    profile.hide_setup_checklist = True
    profile.save(update_fields=['hide_setup_checklist'])
    return JsonResponse({'status': 'hidden'})
