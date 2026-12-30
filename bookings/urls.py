from django.urls import path

from . import views

app_name = "bookings"

urlpatterns = [
    path("", views.booking_list, name="list"),
    path("dashboard/", views.customer_dashboard, name="customer_dashboard"),
    path("<str:booking_id>/", views.booking_detail, name="detail"),
    path("<str:booking_id>/cancel/", views.customer_cancel_booking, name="cancel"),
    path("<str:booking_id>/print/", views.booking_print, name="print"),
]
