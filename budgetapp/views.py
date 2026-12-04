from django.http import HttpResponse
from django.utils.http import url_has_allowed_host_and_scheme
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

def create_default_categories(user):
    """The starting groups and categories every new user gets."""
    for category in main_category_list:
        main_category.objects.create(user_id=user, category_name=category, family_id=None)
    for category in category_list:
        group = main_category.objects.get(user_id=user, category_name=basic_main_category[category])
        categories_table.objects.create(user_id=user, categories_name=category, family_id=None, main_category_id=group)


def registration_allowed(email):
    """Open sign-up only if enabled, otherwise only for emails with a pending family invitation."""
    if settings.ALLOW_PUBLIC_REGISTRATION:
        return True
    email = (email or "").strip()
    if not email:
        return False
    from accounts.models import AccountShare
    return (AccountShare.objects.filter(email__iexact=email, status=AccountShare.PENDING).exists()
            or invitationstatus.objects.filter(email_sent__iexact=email, invitation_status='invitation sent').exists())


def loginpage(request):
    if request.method == "POST":
        form = AuthenticationForm(data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            nxt = request.POST.get("next") or request.GET.get("next")
            if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(nxt)
            return redirect("dashboard_view")
        else:
            nxt = request.POST.get("next")
            return redirect("/?failed=1" + ("&next=" + nxt if nxt and nxt.startswith("/") else ""))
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
            create_default_categories(user)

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

# ---------- install on phone (progressive web app)
from django.templatetags.static import static as static_url
from django.http import JsonResponse as PlainJsonResponse


def pwa_manifest(request):
    prefix = request.META.get("HTTP_X_INGRESS_PATH", "")
    return PlainJsonResponse({
        "name": "MoneyNut",
        "short_name": "MoneyNut",
        "description": "Your private budget and spending tracker",
        "start_url": prefix + "/expense/dashboard/",
        "scope": prefix + "/",
        "display": "standalone",
        "background_color": "#F5F6F8",
        "theme_color": "#0B6B53",
        "icons": [
            {"src": static_url("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static_url("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static_url("icons/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, content_type="application/manifest+json")


SERVICE_WORKER = """// MoneyNut service worker: lets the app install on phones.
// Pages always come from the network (your data stays fresh); only the
// fixed files (styles, scripts, icons) are cached for speed.
const CACHE = 'mn-static-v1';
self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(
  caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim())));
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || !url.pathname.includes('/static/')) return;
  e.respondWith(caches.open(CACHE).then(async (cache) => {
    const hit = await cache.match(e.request);
    const fresh = fetch(e.request).then((res) => { if (res.ok) cache.put(e.request, res.clone()); return res; });
    return hit || fresh;
  }));
});
"""


def service_worker(request):
    response = HttpResponse(SERVICE_WORKER, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    return response



# ---------- Personal / Family switch
def set_scope(request):
    from budgetapp.scope import SESSION_KEY, FAMILY, PERSONAL, Scope
    if request.method == "POST" and request.user.is_authenticated:
        wanted = FAMILY if request.POST.get("scope") == FAMILY else PERSONAL
        if wanted == FAMILY and not Scope(request.user, FAMILY).is_family:
            wanted = PERSONAL
        request.session[SESSION_KEY] = wanted
    nxt = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = "/"
    return redirect(nxt)
