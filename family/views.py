"""The old Family pages are now part of the main pages (the Personal / Family
switch) and joint accounts are shared from the Accounts page. Old links and
bookmarks land on the Joint accounts section instead of breaking."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse


@login_required
def moved(request, *args, **kwargs):
    return redirect(reverse("add_account") + "#joint")
