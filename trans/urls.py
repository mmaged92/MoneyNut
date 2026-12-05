from django.urls import path
from . import views

urlpatterns = [
    path('',views.trans_add,name="trans_page"),
    path('view/',views.trans_view,name="trans_view"),
    path('all/',views.trans_all,name="trans_all"),
    path('search/',views.trans_search,name="trans_search"),
    path('account_get/',views.Account_get,name="trans_account"),
    path('io_get/',views.IO_get,name="trans_io"),
    path('refresh_categorization/',views.refresh_categorization,name="refresh_categorization"),
    path('file_mapping/',views.file_mapping,name="file_mapping"),
    path('upload/preview/', views.upload_preview, name="upload_preview"),
    path('upload/check/', views.upload_check, name="upload_check"),
    path('upload/map/', views.upload_map, name="upload_map"),
    path('upload/confirm/', views.upload_confirm, name="upload_confirm"),

    path('descriptionupdate/',views.description_update,name="description_update"),
    path('date_update/',views.date_update,name="date_update"),
    path('amount_update/',views.amount_update,name="amount_update"),
    path('category_update/',views.category_update,name="category_update"),
    path('IO_update/',views.IO_update,name="IO_update"),
    path('account_update/',views.account_update,name="account_update"),
    path('delete/',views.transaction_delete,name="transaction_delete"),
    path('notes_update/',views.notes_update,name="notes_update"),
    path('split/',views.split_transaction,name="split_transaction"),
    path('alerts/clear/',views.alert_clear,name="alert_clear"),
    path('alerts/scan/',views.alert_scan,name="alert_scan"),
    path('review/approve/',views.review_approve,name="review_approve"),
    path('bulk_category/',views.bulk_category,name="bulk_category"),
    path('remember/',views.remember_keyword,name="remember_keyword"),
    path('autocategorize/',views.autocategorize,name="autocategorize"),
    path('autocat_status/',views.autocat_status,name="autocat_status"),

    path('keyword/',views.keyword_insert,name="keyword"),
    path('keyword/all',views.keyword_all,name="keyword_all"),
    path('keyword/delete',views.keyword_delete,name="keyword_delete"),
    # path('keyword/add',views.keyword_add,name="keyword_add"),
    path('keyword/update',views.keyword_update,name="keyword_update"),
    path('keyword/category',views.keyword_category_get,name="keyword_category"),
    path('keyword/categoryupdate',views.keyword_category_update,name="keyword_category_update"),

]
