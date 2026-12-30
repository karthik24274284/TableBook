"""Owner booking management: list, detail and status actions."""
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import owner_required

from .models import Booking
from .services import (
    ACTIVE_STATUSES,
    BookingError,
    cancel_booking,
    complete_booking,
    confirm_booking,
    reject_booking,
)


def _owner_ready(request):
    owner = getattr(request.user, "owner_profile", None)
    if owner is None or not owner.is_approved:
        return None
    return owner


def _month_bounds(today):
    start = today.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)


@owner_required
def booking_list(request):
    owner = _owner_ready(request)
    if owner is None:
        messages.warning(request, "Your business account must be approved before you can manage bookings.")
        return redirect("owner:dashboard")

    qs = Booking.objects.filter(restaurant__owner=owner).select_related("customer", "restaurant", "table")
    today = timezone.localdate()

    period = request.GET.get("period", "all")
    if period == "today":
        qs = qs.filter(date=today)
    elif period == "week":
        week_start = today - timedelta(days=today.weekday())
        qs = qs.filter(date__gte=week_start, date__lte=week_start + timedelta(days=6))
    elif period == "month":
        start, end = _month_bounds(today)
        qs = qs.filter(date__gte=start, date__lte=end)
    else:
        period = "all"

    status = request.GET.get("status", "")
    if status not in Booking.Status.values:
        status = ""
    if status:
        qs = qs.filter(status=status)

    restaurant_slug = request.GET.get("restaurant", "")
    if restaurant_slug:
        qs = qs.filter(restaurant__slug=restaurant_slug, restaurant__owner=owner)

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(booking_id__icontains=q)
            | Q(customer__username__icontains=q)
            | Q(customer__first_name__icontains=q)
            | Q(customer__last_name__icontains=q)
            | Q(customer__email__icontains=q)
            | Q(customer__phone__icontains=q)
        )

    if period == "all":
        qs = qs.order_by("-date", "-start_time")
    else:
        qs = qs.order_by("date", "start_time")

    all_for_owner = Booking.objects.filter(restaurant__owner=owner)
    counts = {
        "pending": all_for_owner.filter(status=Booking.Status.PENDING).count(),
        "confirmed": all_for_owner.filter(status=Booking.Status.CONFIRMED).count(),
        "today": all_for_owner.filter(date=today).exclude(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]).count(),
        "total": all_for_owner.count(),
    }

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    context = {
        "page_obj": page_obj,
        "counts": counts,
        "period": period,
        "status": status,
        "status_choices": Booking.Status.choices,
        "restaurants": owner.restaurants.all(),
        "selected_restaurant": restaurant_slug,
        "q": q,
        "today": today,
    }
    return render(request, "owner/bookings.html", context)


@owner_required
def booking_detail(request, booking_id):
    owner = _owner_ready(request)
    if owner is None:
        return redirect("owner:dashboard")
    booking = get_object_or_404(
        Booking.objects.select_related("customer", "restaurant", "table", "customer__customer_profile"),
        booking_id=booking_id,
        restaurant__owner=owner,
    )
    context = {
        "booking": booking,
        "can_accept": booking.status == Booking.Status.PENDING and booking.start_at > timezone.now(),
        "can_reject": booking.status == Booking.Status.PENDING,
        "can_cancel": booking.status in ACTIVE_STATUSES and booking.start_at > timezone.now(),
        "can_complete": booking.status == Booking.Status.CONFIRMED and booking.start_at <= timezone.now(),
        "now": timezone.now(),
    }
    return render(request, "owner/booking_detail.html", context)


@owner_required
@require_POST
def booking_action(request, booking_id, action):
    owner = _owner_ready(request)
    if owner is None:
        return redirect("owner:dashboard")
    booking = get_object_or_404(Booking, booking_id=booking_id, restaurant__owner=owner)
    reason = request.POST.get("reason", "").strip()[:255]

    try:
        if action == "accept":
            confirm_booking(booking)
            messages.success(request, f"Booking {booking.booking_id} is confirmed.")
        elif action == "reject":
            reject_booking(booking, reason=reason)
            messages.success(request, f"Booking {booking.booking_id} was rejected.")
        elif action == "cancel":
            cancel_booking(booking, by=Booking.CancelledBy.OWNER, reason=reason)
            messages.success(request, f"Booking {booking.booking_id} was cancelled.")
        elif action == "complete":
            complete_booking(booking)
            messages.success(request, f"Booking {booking.booking_id} is marked as completed.")
        else:
            raise Http404("Unknown action")
    except BookingError as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("owner_bookings:detail", booking_id=booking.booking_id)
