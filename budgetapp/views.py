from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from target.models import categories_table, main_category
from django.contrib.auth import login, logout
from .forms import CreateUserForm
from django.contrib import messages
from userprofile.models import UserProfile
from django.conf import settings
from family.models import invitationstatus
# from django.contrib.auth.decorators import login_required

# def main(request):
#     if request.method == "POST":
#         form = AuthenticationForm(data=request.POST)
#         if form.is_valid():
#             login(request, form.get_user())
#             return redirect("dashboard")
#     else:
#         form = AuthenticationForm()
#     return render(request, "main.html" , {"form" : form })
main_category_list = ['Transportation',
                      'Car',
                      'Entertainment',
                      'Food',
                      'Home',
                      'Utilities',
                      'Gifts and Donations',
                      'Shopping',
                      'Miscellaneous',
                      'Loans',
                      'income',
                      'transfer',
                      'credit card payment',
                      'cashback',
                      'unassigned'
                    ]

category_list = ['housing', 
                 'utilities', 
                 'car payment', 
                 'gas', 
                 'groceries',
                  'property tax',
                  'home insurance',
                  'car insurance',
                   'internet',
                   'mobile bills',
                    'car wash',
                    'subscription',
                    'food delivery',
                    'entertainment',
                    'home improvement',
                    'gifts',
                    'donations',
                    'Egypt Expenses',
                    'personal care',
                    'transportation',
                    'miscellaneous',
                    'car maintenance',
                    'home maintenance',
                    'pet care',
                    'loans',
                    'health',
                    'clothes',
                    'sport',
                    'credit card payment',
                    'refund or cashback',
                    'transfer',
                    'unassigned',
                    'income']

basic_main_category ={
                'housing':'Home', 
                 'utilities' : 'Utilities', 
                 'car payment':'Car', 
                 'gas':'Car', 
                 'groceries':'Food',
                  'property tax':'Home',
                  'home insurance':'Home',
                  'car insurance':'Car',
                   'internet':'Utilities',
                   'mobile bills':'Utilities',
                    'car wash':'Car',
                    'subscription':'Entertainment',
                    'food delivery':'Food',
                    'entertainment':'Entertainment',
                    'home improvement':'Home',
                    'gifts':'Gifts and Donations',
                    'donations':'Gifts and Donations',
                    'Egypt Expenses':'Entertainment',
                    'personal care':'Shopping',
                    'transportation':'Transportation',
                    'miscellaneous':'Miscellaneous',
                    'car maintenance':'Car',
                    'home maintenance':'Home',
                    'pet care':'Shopping',
                    'loans':'Loans',
                    'health':'Shopping',
                    'clothes':'Shopping',
                    'sport':'Entertainment',
                    'credit card payment':'credit card payment',
                    'refund or cashback':'cashback',
                    'transfer':'transfer',
                    'unassigned':'Miscellaneous',
                    'income':'income'
}

def registration_allowed(email):
    """Open sign-up only if enabled, otherwise only for emails with a pending family invitation."""
    if settings.ALLOW_PUBLIC_REGISTRATION:
        return True
    email = (email or "").strip()
    return bool(email) and invitationstatus.objects.filter(
        email_sent__iexact=email, invitation_status='invitation sent').exists()


def loginpage(request):
    if request.method == "POST":
        form = AuthenticationForm(data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            return redirect("dashboard_view")
        else:
            return redirect("/?failed=1")
    else:
        form = AuthenticationForm()

    if request.user.is_authenticated:
        return redirect('dashboard_view')
    return render(request, "loginpage.html" , {"form" : form })

def register(request):
    form = CreateUserForm()
    if request.method == "POST":
        form = CreateUserForm(request.POST)
        if not registration_allowed(request.POST.get("email")):
            return redirect("/register/?invite_only=1")
        if form.is_valid():
            login(request, form.save())
            user = request.user
            UserProfile.objects.create(user_id=user)
            family_id=None
            for category in main_category_list:
                main_category.objects.create(user_id=user,category_name=category,family_id=family_id)
            for category in category_list:
                main_category_name = main_category.objects.get(user_id=user,category_name=basic_main_category[category])
                categories_table.objects.create(user_id=user,categories_name=category,family_id=family_id,main_category_id=main_category_name)
             
            return redirect("dashboard_view")

        else:
            return redirect("/register/?failed=1")
        
    if request.user.is_authenticated:
        return redirect('dashboard_view')
    
    
    
    

    context = {"form" : form }
    return render(request, "register.html" , context)



def logout_view(request):
    # Logging out changes state, so only a POST (the menu's Logout button) does it.
    # A plain visit to /logout/ just goes back to the start page instead of crashing.
    if request.method == "POST":
        logout(request)
    return redirect("loginpage")

def about(request):
    return render(request, "about.html")
def terms(request):
    return render(request, "terms.html")
def contact(request):
    return render(request, "contact.html")
def privacy(request):
    return render(request, "privacy.html")