from django.urls import path

from . import views

app_name = "restaurants"

urlpatterns = [
    path("", views.restaurant_list, name="list"),
    path("<slug:slug>/", views.restaurant_detail, name="detail"),
    path("<slug:slug>/book/", views.book_table, name="book"),
    path("<slug:slug>/availability/", views.availability_api, name="availability"),
    path("<slug:slug>/favourite/", views.toggle_favourite, name="favourite"),
]
