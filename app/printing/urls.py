"""URL configuration for QATrace printing workflows."""

from django.urls import path

from . import views

app_name = "printing"

urlpatterns = [
    path("new/", views.label_entry, name="label_entry"),
    path("<int:pk>/created/", views.label_created, name="label_created"),
]
