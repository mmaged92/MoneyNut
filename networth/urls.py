from django.urls import path

from . import views

urlpatterns = [
    path("", views.net_worth, name="net_worth"),
    path("asset/add/", views.asset_add, name="nw_asset_add"),
    path("asset/<int:pk>/", views.asset_update, name="nw_asset_update"),
    path("debt/add/", views.debt_add, name="nw_debt_add"),
    path("debt/<int:pk>/", views.debt_update, name="nw_debt_update"),
    path("account/<int:pk>/", views.account_group, name="nw_account_group"),
    path("prices/refresh/", views.refresh_prices, name="nw_refresh_prices"),
]
