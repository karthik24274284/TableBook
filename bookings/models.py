"""Booking model with business constraints and indexes."""
import secrets
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from restaurants.models import DiningTable, Restaurant


def estimate_bill(cost_for_two, guests):
    """Approximate food bill for `guests` people, based on the venue's cost for two."""
    amount = Decimal(str(cost_for_two)) * Decimal(guests) / Decimal(2)
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def generate_booking_id():
    """Create a unique, human-readable booking ID such as TB-261229-K7M2QX."""
    day = timezone.localdate().strftime("%y%m%d")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(25):
        suffix = "".join(secrets.choice(alphabet) for _ in range(5))
        candidate = f"TB-{day}-{suffix}"
        if not Booking.objects.filter(booking_id=candidate).exists():
            return candidate
    raise RuntimeError("Could not generate a unique booking ID. Try again.")


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    class CancelledBy(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        OWNER = "owner", "Restaurant owner"
        ADMIN = "admin", "Administrator"

    booking_id = models.CharField(max_length=20, unique=True, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookings")
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="bookings")
    table = models.ForeignKey(DiningTable, on_delete=models.PROTECT, related_name="bookings")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    guests = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(50)])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    special_request = models.TextField(blank=True, max_length=500)
    cancelled_by = models.CharField(max_length=10, choices=CancelledBy.choices, blank=True)
    cancellation_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-start_time"]
        indexes = [
            models.Index(fields=["table", "date", "status"], name="booking_table_date_idx"),
            models.Index(fields=["restaurant", "date"], name="booking_rest_date_idx"),
            models.Index(fields=["customer", "date"], name="booking_cust_date_idx"),
            models.Index(fields=["status", "date"], name="booking_status_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(guests__gte=1), name="booking_guests_gte_1"),
            models.CheckConstraint(condition=Q(end_time__gt=models.F("start_time")), name="booking_end_after_start"),
        ]

    def save(self, *args, **kwargs):
        if not self.booking_id:
            self.booking_id = generate_booking_id()
        super().save(*args, **kwargs)

    @property
    def start_at(self):
        naive = datetime.combine(self.date, self.start_time)
        return timezone.make_aware(naive, timezone.get_current_timezone())

    @property
    def end_at(self):
        naive = datetime.combine(self.date, self.end_time)
        return timezone.make_aware(naive, timezone.get_current_timezone())

    @property
    def status_css(self):
        return {
            "pending": "warning",
            "confirmed": "success",
            "rejected": "danger",
            "cancelled": "secondary",
            "completed": "info",
        }.get(self.status, "secondary")

    @property
    def is_past(self):
        return self.end_at <= timezone.now()

    @property
    def estimated_cost(self):
        """Approximate bill for this group (food only). Pay at the restaurant."""
        return estimate_bill(self.restaurant.avg_cost_for_two, self.guests)

    def has_review(self):
        return hasattr(self, "review")

    def get_absolute_url(self):
        return reverse("bookings:detail", args=[self.booking_id])

    def __str__(self):
        return f"{self.booking_id} - {self.restaurant.name} on {self.date}"
