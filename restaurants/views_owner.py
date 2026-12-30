"""Owner dashboard: restaurants, gallery, menu, tables, hours, blocks, reviews.

Every restaurant lookup is limited to the logged-in owner's restaurants.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.paginator import Paginator
from django.db.models import Avg, Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import approved_owner_required, owner_required
from accounts.validators import validate_image
from bookings.models import Booking
from bookings.services import ACTIVE_STATUSES
from notifications.services import notify_admins
from reviews.models import Review

from .forms import (
    BusinessHoursFormSet,
    DiningTableForm,
    MenuCategoryForm,
    MenuItemForm,
    RestaurantForm,
    TableBlockForm,
)
from .models import DiningTable, MenuCategory, MenuItem, Restaurant, RestaurantImage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _owner(request):
    return getattr(request.user, "owner_profile", None)


def _owned(request, slug):
    """Restaurant owned by the current user, or 404 (also for other owners)."""
    return get_object_or_404(Restaurant, slug=slug, owner=request.user.owner_profile)


def _month_bounds(today):
    start = today.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@owner_required
def dashboard(request):
    owner = _owner(request)
    if owner is None:
        messages.warning(request, "Complete your business profile first.")
        return redirect("owner:profile")

    if not owner.is_approved:
        return render(request, "owner/pending.html", {"owner": owner})

    restaurants = list(owner.restaurants.all())
    restaurant_ids = [r.pk for r in restaurants]
    bookings = Booking.objects.filter(restaurant_id__in=restaurant_ids)

    now = timezone.localtime()
    today = now.date()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    month_start, month_end = _month_bounds(today)
    active = bookings.exclude(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED])

    stats = {
        "restaurants": len(restaurants),
        "published": sum(1 for r in restaurants if r.status == Restaurant.Status.APPROVED),
        "pending_restaurants": sum(1 for r in restaurants if r.status == Restaurant.Status.PENDING),
        "new_requests": bookings.filter(status=Booking.Status.PENDING).count(),
        "today": active.filter(date=today).count(),
        "week": active.filter(date__gte=week_start, date__lte=week_end).count(),
        "month": active.filter(date__gte=month_start, date__lte=month_end).count(),
        "total": active.count(),
        "tables": DiningTable.objects.filter(restaurant_id__in=restaurant_ids, is_active=True).count(),
        "reviews": Review.objects.filter(restaurant_id__in=restaurant_ids, is_hidden=False).count(),
        "avg_rating": Review.objects.filter(restaurant_id__in=restaurant_ids, is_hidden=False).aggregate(a=Avg("rating"))["a"],
    }

    recent = (
        bookings.select_related("customer", "restaurant", "table")
        .order_by("-created_at")[:8]
    )
    pending_requests = (
        bookings.filter(status=Booking.Status.PENDING)
        .select_related("customer", "restaurant", "table")
        .order_by("date", "start_time")[:5]
    )

    # Bookings per day for the last 7 days (chart data).
    chart_labels, chart_counts = [], []
    for days_ago in range(6, -1, -1):
        day = today - timedelta(days=days_ago)
        chart_labels.append(day.strftime("%d %b"))
        chart_counts.append(active.filter(date=day).count())

    context = {
        "owner": owner,
        "restaurants": restaurants,
        "stats": stats,
        "recent": recent,
        "pending_requests": pending_requests,
        "quick_restaurant": restaurants[0] if restaurants else None,
        "chart_labels": chart_labels,
        "chart_counts": chart_counts,
    }
    return render(request, "owner/dashboard.html", context)


# ---------------------------------------------------------------------------
# Restaurants
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def restaurant_list(request):
    restaurants = (
        _owner(request).restaurants.annotate(
            table_count=Count("tables", distinct=True), booking_count=Count("bookings", distinct=True)
        )
    )
    return render(request, "owner/restaurant_list.html", {"restaurants": restaurants})


@owner_required
@approved_owner_required
def restaurant_create(request):
    form = RestaurantForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        restaurant = form.save(commit=False)
        restaurant.owner = _owner(request)
        restaurant.status = Restaurant.Status.PENDING
        restaurant.admin_note = ""
        restaurant.save()
        form.save_m2m()
        notify_admins(
            "New restaurant waiting for approval",
            f"{restaurant.name} in {restaurant.city} was submitted by {restaurant.owner.business_name}.",
            reverse("adminpanel:restaurants"),
        )
        messages.success(
            request,
            "Restaurant submitted for approval. Add tables and opening hours now so it is ready when approved.",
        )
        return redirect("owner:restaurant_detail", slug=restaurant.slug)
    return render(request, "owner/restaurant_form.html", {"form": form, "mode": "create"})


@owner_required
@approved_owner_required
def restaurant_detail(request, slug):
    restaurant = _owned(request, slug)
    today = timezone.localdate()
    context = {
        "restaurant": restaurant,
        "hour_rows": restaurant.business_hours.all(),
        "table_count": restaurant.tables.count(),
        "active_tables": restaurant.tables.filter(is_active=True).count(),
        "menu_count": MenuItem.objects.filter(category__restaurant=restaurant).count(),
        "image_count": restaurant.images.count(),
        "pending_count": restaurant.bookings.filter(status=Booking.Status.PENDING).count(),
        "upcoming_count": restaurant.bookings.filter(status__in=ACTIVE_STATUSES, date__gte=today).count(),
        "rating": restaurant.rating_summary(),
    }
    return render(request, "owner/restaurant_detail.html", context)


@owner_required
@approved_owner_required
def restaurant_edit(request, slug):
    restaurant = _owned(request, slug)
    form = RestaurantForm(request.POST or None, request.FILES or None, instance=restaurant)
    if request.method == "POST" and form.is_valid():
        restaurant = form.save(commit=False)
        if restaurant.status == Restaurant.Status.REJECTED:
            restaurant.status = Restaurant.Status.PENDING
            restaurant.admin_note = ""
            restaurant.save()
            notify_admins(
                "Restaurant resubmitted for approval",
                f"{restaurant.name} in {restaurant.city} was updated and needs a new review.",
                reverse("adminpanel:restaurants"),
            )
            messages.success(request, "Restaurant updated and sent for approval again.")
        else:
            restaurant.save()
            messages.success(request, "Restaurant information updated.")
        form.save_m2m()
        return redirect("owner:restaurant_detail", slug=restaurant.slug)
    return render(request, "owner/restaurant_form.html", {"form": form, "mode": "edit", "restaurant": restaurant})


# ---------------------------------------------------------------------------
# Gallery
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def restaurant_images(request, slug):
    restaurant = _owned(request, slug)
    if request.method == "POST":
        action = request.POST.get("action", "upload")

        if action == "upload":
            files = request.FILES.getlist("images")
            if not files:
                messages.error(request, "Choose at least one image to upload.")
            elif len(files) > settings.MAX_GALLERY_UPLOAD:
                messages.error(request, f"Upload at most {settings.MAX_GALLERY_UPLOAD} images at a time.")
            else:
                added = 0
                for upload in files:
                    try:
                        validate_image(upload)
                    except DjangoValidationError as exc:
                        messages.error(request, f"{upload.name}: {' '.join(exc.messages)}")
                        continue
                    caption = (request.POST.get("caption") or "").strip()[:150]
                    RestaurantImage.objects.create(restaurant=restaurant, image=upload, caption=caption)
                    added += 1
                if added:
                    messages.success(request, f"{added} image(s) added to the gallery.")
                    return redirect("owner:images", slug=restaurant.slug)

        elif action == "delete":
            image = get_object_or_404(RestaurantImage, pk=request.POST.get("image_id"), restaurant=restaurant)
            if restaurant.cover_image and image.image.name == restaurant.cover_image.name:
                restaurant.cover_image = ""
                restaurant.save(update_fields=["cover_image", "updated_at"])
            image.delete()
            messages.info(request, "Image removed.")
            return redirect("owner:images", slug=restaurant.slug)

        elif action == "set_cover":
            image = get_object_or_404(RestaurantImage, pk=request.POST.get("image_id"), restaurant=restaurant)
            restaurant.cover_image = image.image.name
            restaurant.save(update_fields=["cover_image", "updated_at"])
            messages.success(request, "Cover image updated.")
            return redirect("owner:images", slug=restaurant.slug)

    return render(
        request,
        "owner/images.html",
        {"restaurant": restaurant, "images": restaurant.images.all(), "max_upload": settings.MAX_GALLERY_UPLOAD},
    )


# ---------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def menu(request, slug):
    restaurant = _owned(request, slug)
    category_form = MenuCategoryForm()

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "add_category":
            category_form = MenuCategoryForm(request.POST)
            if category_form.is_valid():
                category = category_form.save(commit=False)
                category.restaurant = restaurant
                category.save()
                messages.success(request, f"Category '{category.name}' added.")
                return redirect("owner:menu", slug=restaurant.slug)
            messages.error(request, "Could not add the category. A category with this name may already exist.")

        elif action == "delete_category":
            category = get_object_or_404(MenuCategory, pk=request.POST.get("category_id"), restaurant=restaurant)
            category.delete()
            messages.info(request, "Category and its items were removed.")
            return redirect("owner:menu", slug=restaurant.slug)

        elif action == "delete_item":
            item = get_object_or_404(MenuItem, pk=request.POST.get("item_id"), category__restaurant=restaurant)
            item.delete()
            messages.info(request, f"'{item.name}' was removed from the menu.")
            return redirect("owner:menu", slug=restaurant.slug)

        elif action == "toggle_item":
            item = get_object_or_404(MenuItem, pk=request.POST.get("item_id"), category__restaurant=restaurant)
            item.is_available = not item.is_available
            item.save(update_fields=["is_available", "updated_at"])
            messages.success(request, f"'{item.name}' is now {'available' if item.is_available else 'unavailable'}.")
            return redirect("owner:menu", slug=restaurant.slug)

    categories = restaurant.menu_categories.prefetch_related("items").all()
    return render(
        request,
        "owner/menu.html",
        {"restaurant": restaurant, "categories": categories, "category_form": category_form},
    )


@owner_required
@approved_owner_required
def menu_item_form(request, slug, item_id=None):
    restaurant = _owned(request, slug)
    item = None
    if item_id is not None:
        item = get_object_or_404(MenuItem, pk=item_id, category__restaurant=restaurant)
    if not restaurant.menu_categories.exists():
        messages.info(request, "Add a menu category first.")
        return redirect("owner:menu", slug=restaurant.slug)

    form = MenuItemForm(request.POST or None, request.FILES or None, instance=item, restaurant=restaurant)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if obj.category.restaurant_id != restaurant.pk:
            messages.error(request, "Choose a category that belongs to this restaurant.")
        else:
            obj.save()
            messages.success(request, f"Menu item '{obj.name}' saved.")
            return redirect("owner:menu", slug=restaurant.slug)
    return render(
        request,
        "owner/menu_item_form.html",
        {"form": form, "restaurant": restaurant, "item": item},
    )


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def tables(request, slug):
    restaurant = _owned(request, slug)
    form = DiningTableForm(request.POST if request.method == "POST" else None, restaurant=restaurant)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add":
            if form.is_valid():
                table = form.save(commit=False)
                table.restaurant = restaurant
                table.save()
                messages.success(request, f"Table '{table.name}' added.")
                return redirect("owner:tables", slug=restaurant.slug)
            messages.error(request, "Could not add the table. Check the name (it must be unique) and capacity.")
        elif action == "toggle":
            table = get_object_or_404(DiningTable, pk=request.POST.get("table_id"), restaurant=restaurant)
            table.is_active = not table.is_active
            table.save(update_fields=["is_active", "updated_at"])
            messages.success(request, f"{table.name} is now {'active' if table.is_active else 'inactive'}.")
            return redirect("owner:tables", slug=restaurant.slug)
        elif action == "delete":
            table = get_object_or_404(DiningTable, pk=request.POST.get("table_id"), restaurant=restaurant)
            try:
                table.delete()
                messages.info(request, "Table removed.")
            except ProtectedError:
                messages.error(request, "This table has bookings, so it cannot be deleted. Make it inactive instead.")
            return redirect("owner:tables", slug=restaurant.slug)

    return render(
        request,
        "owner/tables.html",
        {"restaurant": restaurant, "tables": restaurant.tables.all(), "form": form},
    )


# ---------------------------------------------------------------------------
# Opening hours
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def business_hours(request, slug):
    restaurant = _owned(request, slug)
    existing_days = set(restaurant.business_hours.values_list("day_of_week", flat=True))
    for day in range(7):
        if day not in existing_days:
            restaurant.business_hours.create(day_of_week=day, open_time="11:00", close_time="23:00", is_closed=False)

    formset = BusinessHoursFormSet(
        request.POST or None, queryset=restaurant.business_hours.order_by("day_of_week"), prefix="hours"
    )
    if request.method == "POST" and formset.is_valid():
        for form in formset:
            if form.has_changed() or form.instance.pk:
                instance = form.save(commit=False)
                instance.restaurant = restaurant
                instance.save()
        messages.success(request, "Opening hours updated.")
        return redirect("owner:hours", slug=restaurant.slug)

    return render(request, "owner/hours.html", {"restaurant": restaurant, "formset": formset})


# ---------------------------------------------------------------------------
# Blocked tables / dates
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def table_blocks(request, slug):
    restaurant = _owned(request, slug)
    form = TableBlockForm(request.POST or None, restaurant=restaurant)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add":
            if form.is_valid():
                form.save()
                messages.success(request, "Block added. The affected tables cannot be booked for that time.")
                return redirect("owner:blocks", slug=restaurant.slug)
            messages.error(request, "Could not add the block. Check the date, times and table.")
        elif action == "delete":
            block = get_object_or_404(restaurant.table_blocks, pk=request.POST.get("block_id"))
            block.delete()
            messages.info(request, "Block removed.")
            return redirect("owner:blocks", slug=restaurant.slug)

    blocks = restaurant.table_blocks.select_related("table").all()
    return render(
        request,
        "owner/blocks.html",
        {"restaurant": restaurant, "form": form, "blocks": blocks, "today": timezone.localdate()},
    )


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
@owner_required
@approved_owner_required
def reviews_list(request):
    owner = _owner(request)
    qs = Review.objects.filter(restaurant__owner=owner).select_related("customer", "restaurant", "booking")
    visible = qs.filter(is_hidden=False)
    summary = {
        "count": visible.count(),
        "average": visible.aggregate(a=Avg("rating"))["a"],
        "latest": qs.first(),
    }
    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(request, "owner/reviews.html", {"page_obj": page_obj, "summary": summary})
