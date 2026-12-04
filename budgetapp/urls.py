"""
URL configuration for budgetapp project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from django.urls import re_path
from . import views


urlpatterns = [
    path('admin/', admin.site.urls),
    path('about/', views.about, name="about"),
    path('terms/', views.terms, name="terms"),
    path('contact/', views.contact, name="contact"),
    path('privacy/', views.privacy, name="privacy"),
    path('', views.loginpage, name="loginpage"),
    path('register/', views.register, name="register"),
    path('logout/',views.logout_view, name="logout"),
    path('manifest.webmanifest', views.pwa_manifest, name="pwa_manifest"),
    path('sw.js', views.service_worker, name="service_worker"),
    path('view/', views.set_scope, name="set_scope"),
    path('trans/',include('trans.urls')),
    path('target/', include('target.urls')),
    path('expense/', include('expense.urls')),
    path('accounts/', include('accounts.urls')),
    path('family/', include('family.urls')),
    path('saving/', include('saving.urls')),
    path('profile/', include('userprofile.urls')),
    path('networth/', include('networth.urls')),
    path('investments/', include('invest.urls')),
    
    path('reset_password/', auth_views.PasswordResetView.as_view(template_name="ps_email_send.html"), name="reset_password"),
    path('reset_password_sent/', auth_views.PasswordResetDoneView.as_view(template_name="ps_email_sent.html"),name="password_reset_done"),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name="ps_page.html"), name="password_reset_confirm"),
    path('reset_password_complete/', auth_views.PasswordResetCompleteView.as_view(template_name="ps_reset_complete.html"), name="password_reset_complete"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # MoneyNut's bundled visual assets currently live under /media.
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
