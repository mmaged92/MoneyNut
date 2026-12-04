from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("", views.investments, name="investments"),
    # old addresses of the retirement tab
    path("retirement/", RedirectView.as_view(url="/investments/rrsp/", permanent=False)),
    path("plans/", RedirectView.as_view(url="/investments/rrsp/", permanent=False)),
    path("account/add/", views.account_add, name="inv_account_add"),
    path("account/<int:pk>/", views.account_update, name="inv_account_update"),
    path("holding/add/", views.holding_add, name="inv_holding_add"),
    path("holding/<int:pk>/", views.holding_update, name="inv_holding_update"),
    path("refresh/", views.refresh, name="inv_refresh"),
    path("search/", views.search, name="inv_search"),
    path("mark/", views.mark, name="inv_mark"),
    path("money/add/", views.contribution_add, name="inv_money_add"),
    path("money/<int:pk>/delete/", views.contribution_delete, name="inv_money_delete"),
    # a tab: rrsp/, rpp/, dpsp/, non-registered/ (TFSA is the main page); keep this last
    path("<slug:section>/", views.investments, name="investments_section"),
]
