from django.contrib import admin

from .models import Complaint, Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "customer", "rating", "is_hidden", "created_at")
    list_filter = ("rating", "is_hidden")
    search_fields = ("restaurant__name", "customer__username", "comment")


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("subject", "user", "restaurant", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("subject", "message", "user__username")
