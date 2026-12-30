from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("booking_id", "customer", "restaurant", "table", "date", "start_time", "end_time", "guests", "status")
    list_filter = ("status", "date", "restaurant")
    search_fields = ("booking_id", "customer__username", "customer__email", "restaurant__name")
    date_hierarchy = "date"
    readonly_fields = ("booking_id", "created_at", "updated_at")
