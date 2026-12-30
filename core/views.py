"""Public home page."""
from django.db.models import Avg, Count, F, Q
from django.shortcuts import render

from bookings.models import Booking
from restaurants.models import Restaurant
from reviews.models import Review


def home(request):
    base = Restaurant.objects.filter(status=Restaurant.Status.APPROVED)

    def with_ratings(qs):
        return qs.prefetch_related("cuisines").annotate(
            avg_rating=Avg("reviews__rating", filter=Q(reviews__is_hidden=False)),
            review_count=Count("reviews", filter=Q(reviews__is_hidden=False)),
        )

    top_order = (F("avg_rating").desc(nulls_last=True), "-review_count", "name")
    restaurants = with_ratings(base.filter(restaurant_type=Restaurant.Type.RESTAURANT)).order_by(*top_order)[:6]
    dhabas = with_ratings(base.filter(restaurant_type=Restaurant.Type.DHABA)).order_by(*top_order)[:6]

    cities = (
        base.values("city")
        .annotate(restaurant_count=Count("id"))
        .order_by("-restaurant_count", "city")[:8]
    )
    reviews = (
        Review.objects.filter(is_hidden=False, rating__gte=4)
        .exclude(comment="")
        .select_related("customer", "restaurant")
        .order_by("-created_at")[:6]
    )

    stats = {
        "restaurants": base.count(),
        "cities": base.values("city").distinct().count(),
        "reviews": Review.objects.filter(is_hidden=False).count(),
        "bookings": Booking.objects.exclude(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]).count(),
    }
    return render(
        request,
        "core/home.html",
        {
            "restaurants": restaurants,
            "dhabas": dhabas,
            "cities": cities,
            "reviews": reviews,
            "stats": stats,
            "type_choices": Restaurant.Type.choices,
        },
    )


def about(request):
    return render(request, "core/about.html")


def contact(request):
    return render(request, "core/contact.html")


def terms(request):
    return render(request, "core/terms.html")


def privacy(request):
    return render(request, "core/privacy.html")
