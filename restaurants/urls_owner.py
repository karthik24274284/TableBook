from django.urls import path

from accounts import views as account_views

from . import views_owner

app_name = "owner"

urlpatterns = [
    path("login/", account_views.PartnerLoginView.as_view(), name="login"),
    path("", views_owner.dashboard, name="dashboard"),
    path("profile/", account_views.owner_business_profile, name="profile"),
    path("restaurants/", views_owner.restaurant_list, name="restaurants"),
    path("restaurants/new/", views_owner.restaurant_create, name="restaurant_create"),
    path("restaurants/<slug:slug>/", views_owner.restaurant_detail, name="restaurant_detail"),
    path("restaurants/<slug:slug>/edit/", views_owner.restaurant_edit, name="restaurant_edit"),
    path("restaurants/<slug:slug>/images/", views_owner.restaurant_images, name="images"),
    path("restaurants/<slug:slug>/menu/", views_owner.menu, name="menu"),
    path("restaurants/<slug:slug>/menu/add/", views_owner.menu_item_form, name="menu_item_create"),
    path("restaurants/<slug:slug>/menu/<int:item_id>/edit/", views_owner.menu_item_form, name="menu_item_edit"),
    path("restaurants/<slug:slug>/tables/", views_owner.tables, name="tables"),
    path("restaurants/<slug:slug>/hours/", views_owner.business_hours, name="hours"),
    path("restaurants/<slug:slug>/blocks/", views_owner.table_blocks, name="blocks"),
    path("reviews/", views_owner.reviews_list, name="reviews"),
]
