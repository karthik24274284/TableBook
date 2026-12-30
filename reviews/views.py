"""Customer review submission and support complaints."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.decorators import customer_required
from bookings.models import Booking
from notifications.services import notify, notify_admins

from .forms import ComplaintForm, ReviewForm
from .models import Complaint


@customer_required
def create_review(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related("restaurant"), booking_id=booking_id, customer=request.user
    )
    if booking.status != Booking.Status.COMPLETED:
        messages.error(request, "You can review a restaurant only after a completed visit.")
        return redirect("bookings:detail", booking_id=booking.booking_id)
    if hasattr(booking, "review"):
        messages.info(request, "You already reviewed this visit.")
        return redirect("bookings:detail", booking_id=booking.booking_id)

    form = ReviewForm(request.POST or None, initial={"rating": "5"})
    if request.method == "POST" and form.is_valid():
        review = form.save(commit=False)
        review.booking = booking
        review.customer = request.user
        review.restaurant = booking.restaurant
        review.save()
        notify(
            booking.restaurant.owner.user,
            "New review received",
            f"{booking.restaurant.name} received a {review.rating}-star review from {request.user.display_name}.",
            reverse("owner:reviews"),
        )
        messages.success(request, "Thank you! Your review is now published.")
        return redirect("bookings:detail", booking_id=booking.booking_id)
    return render(request, "reviews/review_form.html", {"form": form, "booking": booking})


@login_required
def complaint_list(request):
    complaints = Complaint.objects.filter(user=request.user).select_related("restaurant")
    return render(request, "reviews/complaints.html", {"complaints": complaints})


@login_required
def complaint_create(request):
    form = ComplaintForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        complaint.user = request.user
        complaint.save()
        notify_admins(
            "New complaint received",
            f"#{complaint.pk} {complaint.subject} from {request.user.display_name}",
            reverse("adminpanel:complaints"),
        )
        notify(
            request.user,
            "Complaint received",
            f"We received your complaint '{complaint.subject}'. Our team will review it soon.",
            reverse("reviews:complaints"),
        )
        messages.success(request, "Your complaint was submitted. Our support team will review it.")
        return redirect("reviews:complaints")
    return render(request, "reviews/complaint_form.html", {"form": form})
