from django.urls import path

from . import views

urlpatterns = [
    path("", views.request_list, name="procurement_list"),
    path("new/", views.request_create, name="procurement_create"),
    path("<int:pk>/", views.request_detail, name="procurement_detail"),
    path("<int:pk>/order/", views.request_order, name="procurement_order"),
    path("<int:pk>/receive/", views.request_receive, name="procurement_receive"),
    path("<int:pk>/cancel/", views.request_cancel, name="procurement_cancel"),
    path("from-emergency/<int:event_pk>/", views.raise_from_event, name="procurement_from_event"),
]
