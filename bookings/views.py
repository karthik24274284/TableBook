"""Customer dashboard and booking management views."""
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import customer_required
from restaurants.models import Favourite

from .models import Booking
from .services import ACTIVE_STATUSES, BookingError, cancel_booking, customer_can_cancel


@customer_required
def customer_dashboard(request):
    bookings = Booking.objects.filter(customer=request.user).select_related("restaurant", "table")
    today = timezone.localdate()

    upcoming = list(
        bookings.filter(status__in=ACTIVE_STATUSES, date__gte=today).order_by("date", "start_time")[:4]
    )
    counts = {
        "total": bookings.count(),
        "upcoming": bookings.filter(status__in=ACTIVE_STATUSES, date__gte=today).count(),
        "completed": bookings.filter(status=Booking.Status.COMPLETED).count(),
        "cancelled": bookings.filter(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]).count(),
        "reviews": request.user.reviews.count(),
        "favourites": Favourite.objects.filter(user=request.user).count(),
    }
    favourites = list(
        Favourite.objects.filter(user=request.user)
        .select_related("restaurant")
        .filter(restaurant__status="approved")[:3]
    )
    recent = list(bookings.order_by("-created_at")[:5])
    return render(
        request,
        "customer/dashboard.html",
        {"upcoming": upcoming, "counts": counts, "favourites": favourites, "recent": recent, "today": today},
    )


@customer_required
def booking_list(request):
    tab = request.GET.get("tab", "upcoming")
    if tab not in ("upcoming", "past"):
        tab = "upcoming"
    today = timezone.localdate()
    qs = Booking.objects.filter(customer=request.user).select_related("restaurant", "table")

    if tab == "upcoming":
        qs = qs.filter(status__in=ACTIVE_STATUSES, date__gte=today).order_by("date", "start_time")
    else:
        qs = qs.exclude(status__in=ACTIVE_STATUSES, date__gte=today).order_by("-date", "-start_time")

    page_obj = Paginator(qs, 10).get_page(request.GET.get("page"))
    return render(request, "bookings/list.html", {"page_obj": page_obj, "tab": tab})


@customer_required
def booking_detail(request, booking_id):
    # Scoped to the logged-in customer: other customers get 404.
    booking = get_object_or_404(
        Booking.objects.select_related("restaurant", "table", "customer"),
        booking_id=booking_id,
        customer=request.user,
    )
    review = getattr(booking, "review", None)
    context = {
        "booking": booking,
        "review": review,
        "can_cancel": customer_can_cancel(booking),
        "can_review": booking.status == Booking.Status.COMPLETED and review is None,
        "cutoff_hours": settings.BOOKING_CANCELLATION_CUTOFF_HOURS,
        "now": timezone.now(),
    }
    return render(request, "bookings/detail.html", context)


@customer_required
@require_POST
def customer_cancel_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id, customer=request.user)
    try:
        cancel_booking(booking, by=Booking.CancelledBy.CUSTOMER, reason=request.POST.get("reason", ""))
    except BookingError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Booking {booking.booking_id} was cancelled.")
    return redirect("bookings:detail", booking_id=booking.booking_id)


@customer_required
def booking_print(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related("restaurant", "table", "customer"),
        booking_id=booking_id,
        customer=request.user,
    )
    return render(request, "bookings/print.html", {"booking": booking})
