"""Public restaurant discovery: search, detail page, availability API, booking page."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Max, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import customer_required
from bookings.models import estimate_bill
from bookings.services import (
    BookingError,
    bookable_slots,
    create_booking,
    default_booking_date_and_slots,
    generate_slots,
    get_available_tables,
)

from .models import Cuisine, Favourite, Restaurant

SORT_OPTIONS = [
    ("rating", "Top rated"),
    ("cost_low", "Cost: low to high"),
    ("cost_high", "Cost: high to low"),
    ("newest", "Newest first"),
    ("name", "Name (A-Z)"),
]


def fmt_time(value):
    """Format a time object as 7:30 PM."""
    return value.strftime("%I:%M %p").lstrip("0")


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def live_restaurants():
    """Approved restaurants with rating annotations."""
    return (
        Restaurant.objects.filter(status=Restaurant.Status.APPROVED)
        .select_related("owner")
        .prefetch_related("cuisines")
        .annotate(
            avg_rating=Avg("reviews__rating", filter=Q(reviews__is_hidden=False)),
            review_count=Count("reviews", filter=Q(reviews__is_hidden=False)),
        )
    )


def restaurant_list(request):
    params = request.GET
    qs = live_restaurants()

    q = params.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(area__icontains=q)
            | Q(city__icontains=q)
            | Q(description__icontains=q)
            | Q(cuisines__name__icontains=q)
        ).distinct()

    city = params.get("city", "").strip()
    if city:
        qs = qs.filter(city__iexact=city)

    area = params.get("area", "").strip()
    if area:
        qs = qs.filter(area__icontains=area)

    rtype = params.get("type", "").strip()
    if rtype in Restaurant.Type.values:
        qs = qs.filter(restaurant_type=rtype)

    cuisine = params.get("cuisine", "").strip()
    if cuisine:
        qs = qs.filter(cuisines__slug=cuisine)

    min_rating = None
    raw_rating = params.get("min_rating", "").strip()
    if raw_rating:
        try:
            min_rating = float(raw_rating)
        except ValueError:
            min_rating = None
        if min_rating is not None and 1 <= min_rating <= 5:
            qs = qs.filter(avg_rating__gte=min_rating).distinct()
        else:
            min_rating = None

    # Availability filter: only restaurants with a free table for date/time/guests.
    avail_date = parse_date(params.get("date", "") or "")
    avail_time = parse_time(params.get("time", "") or "")
    guests = to_int(params.get("guests"))
    availability_applied = False
    if avail_date and avail_time and guests:
        availability_applied = True
        filtered = []
        for restaurant in qs:
            try:
                if get_available_tables(restaurant, avail_date, avail_time, guests):
                    filtered.append(restaurant)
            except BookingError:
                continue
        qs = filtered

    sort = params.get("sort", "rating")
    if sort not in dict(SORT_OPTIONS):
        sort = "rating"

    if isinstance(qs, list):
        if sort == "rating":
            qs.sort(key=lambda r: (r.avg_rating or 0, r.review_count or 0), reverse=True)
        elif sort == "cost_low":
            qs.sort(key=lambda r: r.avg_cost_for_two)
        elif sort == "cost_high":
            qs.sort(key=lambda r: r.avg_cost_for_two, reverse=True)
        elif sort == "newest":
            qs.sort(key=lambda r: r.created_at, reverse=True)
        else:
            qs.sort(key=lambda r: r.name.lower())
    else:
        order_map = {
            "rating": [F("avg_rating").desc(nulls_last=True), "-review_count", "name"],
            "cost_low": ["avg_cost_for_two", "name"],
            "cost_high": ["-avg_cost_for_two", "name"],
            "newest": ["-created_at"],
            "name": ["name"],
        }
        qs = qs.order_by(*order_map[sort])

    paginator = Paginator(qs, 9)
    page_obj = paginator.get_page(params.get("page"))

    query = params.copy()
    query.pop("page", None)

    context = {
        "page_obj": page_obj,
        "restaurants": page_obj.object_list,
        "total_count": paginator.count,
        "cities": Restaurant.objects.filter(status=Restaurant.Status.APPROVED).values_list("city", flat=True).distinct().order_by("city"),
        "cuisines": Cuisine.objects.filter(restaurants__status=Restaurant.Status.APPROVED).distinct(),
        "type_choices": Restaurant.Type.choices,
        "sort_options": SORT_OPTIONS,
        "rating_choices": [(4.5, "4.5+"), (4.0, "4.0+"), (3.5, "3.5+"), (3.0, "3.0+")],
        "filters": {
            "q": q, "city": city, "area": area, "type": rtype, "cuisine": cuisine,
            "min_rating": raw_rating if min_rating else "", "sort": sort,
            "date": params.get("date", ""), "time": params.get("time", ""),
            "guests": params.get("guests", ""),
        },
        "availability_applied": availability_applied,
        "has_filters": bool(q or city or area or rtype or cuisine or min_rating or availability_applied),
        "querystring": query.urlencode(),
    }
    return render(request, "restaurants/list.html", context)


def restaurant_detail(request, slug):
    restaurant = get_object_or_404(live_restaurants(), slug=slug)
    rating = restaurant.rating_summary()
    today = timezone.localdate()
    max_date = today + timedelta(days=restaurant.advance_booking_days)
    # Open on today when it still has morning slots, else on the next date with free slots.
    slots_date, slots = default_booking_date_and_slots(restaurant, today)
    max_capacity = restaurant.tables.filter(is_active=True).aggregate(m=Max("capacity"))["m"] or 12
    gallery = list(restaurant.images.all())
    hours = list(restaurant.business_hours.all().order_by("day_of_week"))
    categories = list(restaurant.menu_categories.prefetch_related("items").all())
    reviews = list(
        restaurant.reviews.filter(is_hidden=False).select_related("customer").order_by("-created_at")[:12]
    )
    rating_breakdown = []
    for stars in range(5, 0, -1):
        count_ = sum(1 for r in restaurant.reviews.filter(is_hidden=False) if r.rating == stars)
        pct = round(count_ * 100 / rating["count"]) if rating["count"] else 0
        rating_breakdown.append({"stars": stars, "count": count_, "pct": pct})

    is_favourite = False
    if request.user.is_authenticated:
        is_favourite = Favourite.objects.filter(user=request.user, restaurant=restaurant).exists()

    context = {
        "restaurant": restaurant,
        "rating": rating,
        "reviews": reviews,
        "rating_breakdown": rating_breakdown,
        "gallery": gallery,
        "hours": hours,
        "categories": categories,
        "today": today,
        "slots_date": slots_date,
        "max_date": max_date,
        "slots": [(s, fmt_time(s)) for s in slots],
        "guests_range": range(1, min(max(max_capacity, 8), 20) + 1),
        "is_favourite": is_favourite,
        "today_hours": next((h for h in hours if h.day_of_week == today.weekday()), None),
        "weekday": today.weekday(),
        "map_query": f"{restaurant.name}, {restaurant.area}, {restaurant.city}",
    }
    return render(request, "restaurants/detail.html", context)


def availability_api(request, slug):
    """JSON API used by the booking widget and the table selection page.

    GET ?date=YYYY-MM-DD[&time=HH:MM&guests=2]
    Returns bookable slots and, when time + guests are given, the free tables.
    """
    restaurant = get_object_or_404(Restaurant, slug=slug, status=Restaurant.Status.APPROVED)
    date = parse_date(request.GET.get("date", "") or "")
    if date is None:
        return JsonResponse({"ok": False, "message": "Pick a valid date.", "slots": [], "tables": []}, status=400)

    payload = {"ok": True, "date": date.isoformat(), "slots": [], "tables": [], "message": ""}
    try:
        slots = generate_slots(restaurant, date)
    except Exception:
        slots = []
    now = timezone.now()
    payload["slots"] = [
        {"value": slot.strftime("%H:%M"), "label": fmt_time(slot)}
        for slot in bookable_slots(restaurant, date)
    ]
    if not slots:
        payload["message"] = "The restaurant is closed on this date. Pick another date."

    raw_time = request.GET.get("time", "") or ""
    guests = to_int(request.GET.get("guests"))
    if raw_time and guests:
        start_time = parse_time(raw_time)
        if start_time is None:
            payload.update(ok=False, message="Pick a valid time slot.")
            return JsonResponse(payload, status=400)
        try:
            tables = get_available_tables(restaurant, date, start_time, guests)
        except BookingError as exc:
            payload.update(ok=False, message=str(exc))
        else:
            payload["tables"] = [
                {"id": t.pk, "name": t.name, "capacity": t.capacity, "location": t.get_location_display()}
                for t in tables
            ]
            if not tables:
                payload["message"] = "No table is free for this time and group size. Try another slot or fewer guests."
            payload["end_time"] = fmt_time((datetime.combine(date, start_time) + timedelta(minutes=restaurant.booking_duration_minutes)).time())
    return JsonResponse(payload)


@customer_required
def book_table(request, slug):
    restaurant = get_object_or_404(Restaurant, slug=slug, status=Restaurant.Status.APPROVED)
    today = timezone.localdate()
    max_date = today + timedelta(days=restaurant.advance_booking_days)

    if request.method == "POST":
        date = parse_date(request.POST.get("date", "") or "")
        start_time = parse_time(request.POST.get("start_time", "") or "")
        guests = to_int(request.POST.get("guests"))
        table_id = to_int(request.POST.get("table_id"))
        special_request = request.POST.get("special_request", "")
        if not (date and start_time and guests and table_id):
            messages.error(request, "Choose a table, date, time slot and number of guests.")
            return redirect(restaurant.get_absolute_url())
        try:
            booking = create_booking(
                customer=request.user,
                restaurant=restaurant,
                table_id=table_id,
                date=date,
                start_time=start_time,
                guests=guests,
                special_request=special_request,
            )
        except BookingError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Your table request is sent. Booking ID: {booking.booking_id}. The restaurant will confirm it shortly.")
            return redirect("bookings:detail", booking_id=booking.booking_id)
    else:
        date = parse_date(request.GET.get("date", "") or "")
        start_time = parse_time(request.GET.get("time", "") or "")
        guests = to_int(request.GET.get("guests"))
        if not (date and start_time and guests):
            messages.info(request, "Choose a date, time slot and number of guests first.")
            return redirect(restaurant.get_absolute_url())

    error = None
    tables = []
    try:
        tables = get_available_tables(restaurant, date, start_time, guests)
    except BookingError as exc:
        error = str(exc)

    slots = bookable_slots(restaurant, date) if (today <= date <= max_date) else []
    max_capacity = restaurant.tables.filter(is_active=True).aggregate(m=Max("capacity"))["m"] or 12

    context = {
        "restaurant": restaurant,
        "date": date,
        "start_time": start_time,
        "guests": guests,
        "tables": tables,
        "slots": [(s, fmt_time(s)) for s in slots],
        "error": error,
        "today": today,
        "max_date": max_date,
        "guests_range": range(1, min(max(max_capacity, 8), 20) + 1),
        "duration": restaurant.booking_duration_minutes,
        "estimated_cost": estimate_bill(restaurant.avg_cost_for_two, guests),
    }
    return render(request, "restaurants/book.html", context)


@customer_required
@require_POST
def toggle_favourite(request, slug):
    restaurant = get_object_or_404(Restaurant, slug=slug, status=Restaurant.Status.APPROVED)
    favourite, created = Favourite.objects.get_or_create(user=request.user, restaurant=restaurant)
    if created:
        messages.success(request, f"{restaurant.name} was added to your favourites.")
    else:
        favourite.delete()
        messages.info(request, f"{restaurant.name} was removed from your favourites.")
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(restaurant.get_absolute_url())
