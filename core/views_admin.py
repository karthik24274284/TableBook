"""Admin panel views: verification, moderation, monitoring and analytics.

Access is limited to users with role "admin" (superusers are always admin).
"""
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Avg, Count
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required
from accounts.models import RestaurantOwner, User
from bookings.models import Booking
from bookings.services import BookingError, cancel_booking
from notifications.services import notify, send_email
from restaurants.models import Restaurant
from reviews.models import Complaint, Review


def _month_bounds(today):
    start = today.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@admin_required
def dashboard(request):
    today = timezone.localdate()
    bookings = Booking.objects.all()

    stats = {
        "customers": User.objects.filter(role=User.Roles.CUSTOMER).count(),
        "active_customers": User.objects.filter(role=User.Roles.CUSTOMER, is_active=True).count(),
        "owners_total": RestaurantOwner.objects.count(),
        "owners_pending": RestaurantOwner.objects.filter(status=RestaurantOwner.Status.PENDING).count(),
        "restaurants_live": Restaurant.objects.filter(status=Restaurant.Status.APPROVED).count(),
        "restaurants_pending": Restaurant.objects.filter(status=Restaurant.Status.PENDING).count(),
        "restaurants_suspended": Restaurant.objects.filter(status=Restaurant.Status.SUSPENDED).count(),
        "bookings_total": bookings.count(),
        "bookings_today": bookings.filter(date=today).count(),
        "bookings_confirmed": bookings.filter(status=Booking.Status.CONFIRMED).count(),
        "bookings_completed": bookings.filter(status=Booking.Status.COMPLETED).count(),
        "bookings_cancelled": bookings.filter(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]).count(),
        "reviews": Review.objects.filter(is_hidden=False).count(),
        "avg_rating": Review.objects.filter(is_hidden=False).aggregate(a=Avg("rating"))["a"],
        "complaints_open": Complaint.objects.filter(status=Complaint.Status.OPEN).count(),
    }

    trend_labels, trend_counts = [], []
    for days_ago in range(13, -1, -1):
        day = today - timedelta(days=days_ago)
        trend_labels.append(day.strftime("%d %b"))
        trend_counts.append(bookings.filter(created_at__date=day).count())

    status_rows = bookings.values("status").annotate(count=Count("id"))
    status_map = {row["status"]: row["count"] for row in status_rows}
    status_labels = [label for _, label in Booking.Status.choices]
    status_counts = [status_map.get(value, 0) for value, _ in Booking.Status.choices]

    approved = Restaurant.objects.filter(status=Restaurant.Status.APPROVED)
    type_counts = [
        approved.filter(restaurant_type=Restaurant.Type.RESTAURANT).count(),
        approved.filter(restaurant_type=Restaurant.Type.DHABA).count(),
    ]

    context = {
        "stats": stats,
        "trend_labels": trend_labels,
        "trend_counts": trend_counts,
        "status_labels": status_labels,
        "status_counts": status_counts,
        "type_counts": type_counts,
        "recent": bookings.select_related("customer", "restaurant", "table").order_by("-created_at")[:8],
        "pending_owners": RestaurantOwner.objects.filter(status=RestaurantOwner.Status.PENDING).select_related("user")[:5],
        "pending_restaurants": Restaurant.objects.filter(status=Restaurant.Status.PENDING).select_related("owner")[:5],
    }
    return render(request, "adminpanel/dashboard.html", context)


# ---------------------------------------------------------------------------
# Owner verification
# ---------------------------------------------------------------------------
@admin_required
def owners(request):
    qs = RestaurantOwner.objects.select_related("user").annotate(restaurant_count=Count("restaurants"))
    status = request.GET.get("status", "")
    if status in RestaurantOwner.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(business_name__icontains=q) | qs.filter(user__username__icontains=q) | qs.filter(user__email__icontains=q)
    page_obj = Paginator(qs.order_by("-created_at"), 12).get_page(request.GET.get("page"))
    return render(
        request,
        "adminpanel/owners.html",
        {"page_obj": page_obj, "status": status, "status_choices": RestaurantOwner.Status.choices, "q": q},
    )


@admin_required
@require_POST
def owner_action(request, pk):
    owner = get_object_or_404(RestaurantOwner.objects.select_related("user"), pk=pk)
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()[:255]

    if action == "approve":
        owner.status = RestaurantOwner.Status.APPROVED
        owner.admin_note = note
        owner.reviewed_at = timezone.now()
        owner.save(update_fields=["status", "admin_note", "reviewed_at", "updated_at"])
        notify(
            owner.user,
            "Business account approved",
            "Your business is verified. You can now add your restaurants and dhabas.",
            reverse("owner:dashboard"),
        )
        send_email(
            "Your TableBook business account is approved",
            f"Hello {owner.contact_person},\n\nYour business '{owner.business_name}' was approved. "
            "Log in to your owner dashboard to add your restaurant or dhaba, tables and opening hours.\n",
            owner.user.email,
        )
        messages.success(request, f"{owner.business_name} was approved.")

    elif action == "reject":
        owner.status = RestaurantOwner.Status.REJECTED
        owner.admin_note = note
        owner.reviewed_at = timezone.now()
        owner.save(update_fields=["status", "admin_note", "reviewed_at", "updated_at"])
        notify(
            owner.user,
            "Business account rejected",
            note or "Your business details could not be verified. Update them and submit again.",
            reverse("owner:profile"),
        )
        send_email(
            "Your TableBook business account was not approved",
            f"Hello {owner.contact_person},\n\nYour application for '{owner.business_name}' was rejected."
            + (f"\nReason: {note}\n" if note else "\n")
            + "\nUpdate your business details in the owner dashboard and submit again.\n",
            owner.user.email,
        )
        messages.success(request, f"{owner.business_name} was rejected.")

    return redirect(request.POST.get("next") or reverse("adminpanel:owners"))


# ---------------------------------------------------------------------------
# Restaurants
# ---------------------------------------------------------------------------
@admin_required
def restaurants(request):
    qs = Restaurant.objects.select_related("owner").annotate(booking_count=Count("bookings", distinct=True))
    status = request.GET.get("status", "")
    if status in Restaurant.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    rtype = request.GET.get("type", "")
    if rtype in Restaurant.Type.values:
        qs = qs.filter(restaurant_type=rtype)
    else:
        rtype = ""
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(city__icontains=q) | qs.filter(owner__business_name__icontains=q)
    page_obj = Paginator(qs.order_by("-created_at"), 12).get_page(request.GET.get("page"))
    return render(
        request,
        "adminpanel/restaurants.html",
        {
            "page_obj": page_obj, "status": status, "rtype": rtype, "q": q,
            "status_choices": Restaurant.Status.choices, "type_choices": Restaurant.Type.choices,
        },
    )


@admin_required
@require_POST
def restaurant_action(request, pk):
    restaurant = get_object_or_404(Restaurant.objects.select_related("owner__user"), pk=pk)
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()[:255]
    owner_user = restaurant.owner.user

    if action == "approve":
        restaurant.status = Restaurant.Status.APPROVED
        restaurant.admin_note = note
        restaurant.save(update_fields=["status", "admin_note", "updated_at"])
        notify(
            owner_user, "Restaurant approved",
            f"{restaurant.name} is now live on TableBook.", reverse("owner:restaurant_detail", args=[restaurant.slug]),
        )
        messages.success(request, f"{restaurant.name} is now live.")
    elif action == "reject":
        restaurant.status = Restaurant.Status.REJECTED
        restaurant.admin_note = note
        restaurant.save(update_fields=["status", "admin_note", "updated_at"])
        notify(
            owner_user, "Restaurant rejected",
            note or f"{restaurant.name} was not approved. Update the details and submit again.",
            reverse("owner:restaurant_edit", args=[restaurant.slug]),
        )
        messages.success(request, f"{restaurant.name} was rejected.")
    elif action == "suspend":
        restaurant.status = Restaurant.Status.SUSPENDED
        restaurant.admin_note = note
        restaurant.save(update_fields=["status", "admin_note", "updated_at"])
        notify(
            owner_user, "Restaurant suspended",
            f"{restaurant.name} was suspended by an administrator." + (f" Reason: {note}" if note else ""),
            reverse("owner:dashboard"),
        )
        messages.success(request, f"{restaurant.name} was suspended.")
    elif action == "activate":
        restaurant.status = Restaurant.Status.APPROVED
        restaurant.admin_note = note
        restaurant.save(update_fields=["status", "admin_note", "updated_at"])
        notify(owner_user, "Restaurant reactivated", f"{restaurant.name} is live again.", reverse("owner:dashboard"))
        messages.success(request, f"{restaurant.name} is active again.")

    return redirect(request.POST.get("next") or reverse("adminpanel:restaurants"))


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
@admin_required
def customers(request):
    qs = User.objects.filter(role=User.Roles.CUSTOMER).annotate(booking_count=Count("bookings")).order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(username__icontains=q) | qs.filter(email__icontains=q) | qs.filter(first_name__icontains=q) | qs.filter(last_name__icontains=q)
    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "adminpanel/customers.html", {"page_obj": page_obj, "q": q})


@admin_required
@require_POST
def customer_toggle(request, pk):
    user = get_object_or_404(User, pk=pk, role=User.Roles.CUSTOMER)
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    state = "activated" if user.is_active else "deactivated"
    notify(user, f"Account {state}", "Your TableBook account status was changed by support." if not user.is_active else "Welcome back! Your account is active again.")
    messages.success(request, f"Customer {user.username} was {state}.")
    return redirect(request.POST.get("next") or reverse("adminpanel:customers"))


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------
@admin_required
def bookings(request):
    qs = Booking.objects.select_related("customer", "restaurant", "table")
    status = request.GET.get("status", "")
    if status in Booking.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q", "").strip()
    if q:
        qs = (
            qs.filter(booking_id__icontains=q)
            | qs.filter(customer__username__icontains=q)
            | qs.filter(customer__email__icontains=q)
            | qs.filter(restaurant__name__icontains=q)
        )
    page_obj = Paginator(qs.order_by("-created_at"), 20).get_page(request.GET.get("page"))
    return render(
        request,
        "adminpanel/bookings.html",
        {"page_obj": page_obj, "status": status, "q": q, "status_choices": Booking.Status.choices},
    )


@admin_required
@require_POST
def booking_cancel(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    try:
        cancel_booking(booking, by=Booking.CancelledBy.ADMIN, reason=request.POST.get("reason", "") or "Cancelled by administrator")
    except BookingError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Booking {booking.booking_id} was cancelled.")
    return redirect(request.POST.get("next") or reverse("adminpanel:bookings"))


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
@admin_required
def reviews(request):
    qs = Review.objects.select_related("customer", "restaurant", "booking")
    visibility = request.GET.get("visibility", "")
    if visibility == "hidden":
        qs = qs.filter(is_hidden=True)
    elif visibility == "visible":
        qs = qs.filter(is_hidden=False)
    else:
        visibility = ""
    rating = request.GET.get("rating", "")
    if rating.isdigit() and 1 <= int(rating) <= 5:
        qs = qs.filter(rating=int(rating))
    else:
        rating = ""
    page_obj = Paginator(qs.order_by("-created_at"), 15).get_page(request.GET.get("page"))
    return render(
        request,
        "adminpanel/reviews.html",
        {"page_obj": page_obj, "visibility": visibility, "rating": rating},
    )


@admin_required
@require_POST
def review_action(request, pk):
    review = get_object_or_404(Review.objects.select_related("customer", "restaurant"), pk=pk)
    action = request.POST.get("action", "")
    if action == "hide":
        review.is_hidden = True
        review.save(update_fields=["is_hidden", "updated_at"])
        notify(review.customer, "Review hidden", "Your review was hidden by a moderator because it broke our content rules.")
        messages.success(request, "Review hidden from public pages.")
    elif action == "show":
        review.is_hidden = False
        review.save(update_fields=["is_hidden", "updated_at"])
        messages.success(request, "Review is visible again.")
    elif action == "delete":
        review.delete()
        messages.success(request, "Review deleted.")
    return redirect(request.POST.get("next") or reverse("adminpanel:reviews"))


# ---------------------------------------------------------------------------
# Complaints
# ---------------------------------------------------------------------------
@admin_required
def complaints(request):
    qs = Complaint.objects.select_related("user", "restaurant", "booking")
    status = request.GET.get("status", "")
    if status in Complaint.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    page_obj = Paginator(qs.order_by("-created_at"), 12).get_page(request.GET.get("page"))
    return render(
        request,
        "adminpanel/complaints.html",
        {"page_obj": page_obj, "status": status, "status_choices": Complaint.Status.choices},
    )


@admin_required
@require_POST
def complaint_respond(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk)
    status = request.POST.get("status", "")
    response = request.POST.get("admin_response", "").strip()
    if status not in Complaint.Status.values:
        messages.error(request, "Choose a valid status.")
        return redirect("adminpanel:complaints")
    if status in (Complaint.Status.RESOLVED, Complaint.Status.REJECTED) and not response:
        messages.error(request, "Write a response before closing the complaint.")
        return redirect("adminpanel:complaints")
    complaint.status = status
    complaint.admin_response = response
    complaint.save(update_fields=["status", "admin_response", "updated_at"])
    if response:
        notify(
            complaint.user,
            f"Complaint #{complaint.pk} update: {complaint.get_status_display()}",
            response[:400],
            reverse("reviews:complaints"),
        )
    messages.success(request, f"Complaint #{complaint.pk} updated.")
    return redirect(request.POST.get("next") or reverse("adminpanel:complaints"))


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------
@admin_required
def analytics(request):
    today = timezone.localdate()
    active_bookings = Booking.objects.exclude(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED])
    bookings = Booking.objects.all()

    status_map = {row["status"]: row["count"] for row in bookings.values("status").annotate(count=Count("id"))}
    status_counts = [status_map.get(value, 0) for value, _ in Booking.Status.choices]

    monthly_labels, monthly_counts = [], []
    months = (
        active_bookings.annotate(month=TruncMonth("date"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    for row in months:
        if row["month"]:
            monthly_labels.append(row["month"].strftime("%b %Y"))
            monthly_counts.append(row["count"])

    top_restaurants = (
        Restaurant.objects.annotate(
            booking_count=Count("bookings", distinct=True),
            avg_rating=Avg("reviews__rating"),
        )
        .filter(booking_count__gt=0)
        .order_by("-booking_count")[:6]
    )
    city_rows = (
        Restaurant.objects.values("city")
        .annotate(restaurant_count=Count("id"), booking_count=Count("bookings"))
        .order_by("-booking_count", "city")[:8]
    )

    rating_map = {row["rating"]: row["count"] for row in Review.objects.filter(is_hidden=False).values("rating").annotate(count=Count("id"))}
    rating_counts = [rating_map.get(stars, 0) for stars in range(1, 6)]

    type_labels = [label for _, label in Restaurant.Type.choices]
    type_counts = [
        Restaurant.objects.filter(restaurant_type=value).count() for value, _ in Restaurant.Type.choices
    ]

    # New customers per month for the last 6 months.
    signup_labels, signup_counts = [], []
    first_month = today.replace(day=1)
    for months_ago in range(5, -1, -1):
        year = first_month.year
        month = first_month.month - months_ago
        while month <= 0:
            month += 12
            year -= 1
        start = first_month.replace(year=year, month=month, day=1)
        nxt = (start + timedelta(days=32)).replace(day=1)
        signup_labels.append(start.strftime("%b %y"))
        signup_counts.append(User.objects.filter(role=User.Roles.CUSTOMER, date_joined__gte=start, date_joined__lt=nxt).count())

    completion_rate = 0
    if bookings.exists():
        done = bookings.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED]).count()
        completion_rate = round(done * 100 / bookings.count())

    context = {
        "status_labels": [label for _, label in Booking.Status.choices],
        "status_counts": status_counts,
        "monthly_labels": monthly_labels,
        "monthly_counts": monthly_counts,
        "top_restaurants": top_restaurants,
        "city_rows": city_rows,
        "rating_counts": rating_counts,
        "type_labels": type_labels,
        "type_counts": type_counts,
        "signup_labels": signup_labels,
        "signup_counts": signup_counts,
        "completion_rate": completion_rate,
        "summary": {
            "customers": User.objects.filter(role=User.Roles.CUSTOMER).count(),
            "owners": RestaurantOwner.objects.count(),
            "restaurants": Restaurant.objects.count(),
            "bookings": bookings.count(),
            "reviews": Review.objects.filter(is_hidden=False).count(),
            "avg_rating": Review.objects.filter(is_hidden=False).aggregate(a=Avg("rating"))["a"],
            "complaints": Complaint.objects.count(),
            "resolved_complaints": Complaint.objects.filter(status=Complaint.Status.RESOLVED).count(),
        },
    }
    return render(request, "adminpanel/analytics.html", context)
