from django.contrib import admin

from .models import (
    BusinessHours,
    Cuisine,
    DiningTable,
    Favourite,
    MenuCategory,
    MenuItem,
    Restaurant,
    RestaurantImage,
    TableBlock,
)


class RestaurantImageInline(admin.TabularInline):
    model = RestaurantImage
    extra = 0


class MenuItemInline(admin.TabularInline):
    model = MenuItem
    extra = 0


@admin.register(Cuisine)
class CuisineAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("name", "restaurant_type", "city", "owner", "status", "created_at")
    list_filter = ("status", "restaurant_type", "city")
    search_fields = ("name", "city", "area", "owner__business_name")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [RestaurantImageInline]


@admin.register(MenuCategory)
class MenuCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "restaurant", "display_order")
    inlines = [MenuItemInline]


@admin.register(DiningTable)
class DiningTableAdmin(admin.ModelAdmin):
    list_display = ("name", "restaurant", "capacity", "location", "is_active")
    list_filter = ("is_active", "location")


@admin.register(BusinessHours)
class BusinessHoursAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "day_of_week", "open_time", "close_time", "is_closed")


@admin.register(TableBlock)
class TableBlockAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "table", "date", "start_time", "end_time", "reason")


@admin.register(Favourite)
class FavouriteAdmin(admin.ModelAdmin):
    list_display = ("user", "restaurant", "created_at")
