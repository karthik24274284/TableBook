from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("visit/<str:booking_id>/", views.create_review, name="create"),
    path("complaints/", views.complaint_list, name="complaints"),
    path("complaints/new/", views.complaint_create, name="complaint_create"),
]
