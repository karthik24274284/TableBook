from django.urls import path

from . import views_owner

app_name = "owner_bookings"

urlpatterns = [
    path("", views_owner.booking_list, name="list"),
    path("<str:booking_id>/", views_owner.booking_detail, name="detail"),
    path("<str:booking_id>/<str:action>/", views_owner.booking_action, name="action"),
]
