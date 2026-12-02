from django.urls import path, re_path

from . import views

urlpatterns = [
    path('', views.moved, name="family_invite"),
    path('add_family', views.moved, name="add_family"),
    re_path(r'^.*$', views.moved),
]
