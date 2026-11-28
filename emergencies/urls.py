from django.urls import path

from . import views

urlpatterns = [
    path("", views.emergency_list, name="emergency_list"),
    path("new/", views.emergency_create, name="emergency_create"),
    path("<int:pk>/", views.emergency_detail, name="emergency_detail"),
    path("<int:pk>/edit/", views.emergency_edit, name="emergency_edit"),
    path("<int:pk>/requirements/add/", views.requirement_add, name="requirement_add"),
    path("<int:pk>/requirements/<int:requirement_pk>/delete/", views.requirement_delete, name="requirement_delete"),
    path("<int:pk>/transfer/", views.emergency_execute, name="emergency_execute"),
    path("<int:pk>/export.csv", views.emergency_export, name="emergency_export"),
]
