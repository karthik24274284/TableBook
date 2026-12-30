from django.urls import path

from . import views_admin as views

app_name = "adminpanel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("owners/", views.owners, name="owners"),
    path("owners/<int:pk>/action/", views.owner_action, name="owner_action"),
    path("restaurants/", views.restaurants, name="restaurants"),
    path("restaurants/<int:pk>/action/", views.restaurant_action, name="restaurant_action"),
    path("customers/", views.customers, name="customers"),
    path("customers/<int:pk>/toggle/", views.customer_toggle, name="customer_toggle"),
    path("bookings/", views.bookings, name="bookings"),
    path("bookings/<str:booking_id>/cancel/", views.booking_cancel, name="booking_cancel"),
    path("reviews/", views.reviews, name="reviews"),
    path("reviews/<int:pk>/action/", views.review_action, name="review_action"),
    path("complaints/", views.complaints, name="complaints"),
    path("complaints/<int:pk>/respond/", views.complaint_respond, name="complaint_respond"),
    path("analytics/", views.analytics, name="analytics"),
]
