from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CustomerProfile, RestaurantOwner, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role", "phone", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "email", "phone", "first_name", "last_name")
    fieldsets = UserAdmin.fieldsets + (("TableBook", {"fields": ("role", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("TableBook", {"fields": ("role", "email", "phone")}),)


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "area", "created_at")
    search_fields = ("user__username", "user__email", "city", "area")


@admin.register(RestaurantOwner)
class RestaurantOwnerAdmin(admin.ModelAdmin):
    list_display = ("business_name", "user", "city", "status", "created_at")
    list_filter = ("status", "city")
    search_fields = ("business_name", "user__username", "user__email", "phone")
