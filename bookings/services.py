"""Reservation engine.

Every rule about table availability lives here so views, the API and tests
all use the same logic:

* bookings must fall inside opening hours and use a generated time slot
* the table must be active, big enough, not blocked and not already taken
* pending and confirmed bookings both hold a table
* create/confirm run inside a database transaction and lock the table row
  (SELECT ... FOR UPDATE on PostgreSQL) so two simultaneous requests for the
  same table cannot both succeed
"""
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from notifications import emails as booking_emails
from notifications.services import notify
from restaurants.models import DiningTable, Restaurant, TableBlock

from .models import Booking, generate_booking_id

ACTIVE_STATUSES = (Booking.Status.PENDING, Booking.Status.CONFIRMED)


class BookingError(Exception):
    """A booking rule was broken. The message is safe to show to the user."""


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------
def _aware(date, time_value):
    return timezone.make_aware(datetime.combine(date, time_value), timezone.get_current_timezone())


def get_business_hours(restaurant, date):
    return restaurant.business_hours.filter(day_of_week=date.weekday()).first()


def generate_slots(restaurant, date):
    """All valid start times for a date, from opening time up to the last
    slot whose booking still ends before closing time."""
    hours = get_business_hours(restaurant, date)
    if hours is None or hours.is_closed:
        return []
    step = timedelta(minutes=restaurant.slot_interval_minutes)
    duration = timedelta(minutes=restaurant.booking_duration_minutes)
    cursor = datetime.combine(date, hours.open_time)
    closes = datetime.combine(date, hours.close_time)
    slots = []
    while cursor + duration <= closes:
        slots.append(cursor.time())
        cursor += step
    return slots


def bookable_slots(restaurant, date, now=None):
    """Valid slots for a date that are still in the future (for the UI)."""
    now = now or timezone.now()
    return [slot for slot in generate_slots(restaurant, date) if _aware(date, slot) > now]


def default_booking_date_and_slots(restaurant, today=None, now=None):
    """Pick the date shown first in the booking widget.

    Today is used when it still has a morning slot (before 12:00). After that,
    today only has evening slots left, so the next date with free slots is shown
    instead. This way customers always see morning (AM) and evening (PM) times.
    """
    now = now or timezone.now()
    today = today or timezone.localtime(now).date()
    slots = bookable_slots(restaurant, today, now=now)
    if any(slot.hour < 12 for slot in slots):
        return today, slots
    for offset in range(1, restaurant.advance_booking_days + 1):
        date = today + timedelta(days=offset)
        candidate = bookable_slots(restaurant, date, now=now)
        if candidate:
            return date, candidate
    return today, slots


def _block_overlap_q(start_time, end_time):
    """A block overlaps when it has no times (full day) or its times overlap."""
    return Q(start_time__isnull=True) | Q(end_time__isnull=True) | Q(start_time__lt=end_time, end_time__gt=start_time)


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------
def booking_window(restaurant, date, start_time):
    """Check restaurant/date/time rules. Returns (start_datetime, end_datetime)."""
    if restaurant.status != Restaurant.Status.APPROVED:
        raise BookingError("This restaurant is not accepting reservations right now.")

    today = timezone.localdate()
    if date < today:
        raise BookingError("You cannot book a table for a past date.")
    if date > today + timedelta(days=restaurant.advance_booking_days):
        raise BookingError(f"Tables can be booked at most {restaurant.advance_booking_days} days in advance.")

    hours = get_business_hours(restaurant, date)
    if hours is None or hours.is_closed:
        raise BookingError("The restaurant is closed on the selected date.")

    if start_time not in generate_slots(restaurant, date):
        raise BookingError("The selected time is not a valid slot on this date. Pick a time inside opening hours.")

    start_dt = _aware(date, start_time)
    end_dt = start_dt + timedelta(minutes=restaurant.booking_duration_minutes)

    if start_dt <= timezone.now():
        raise BookingError("This time slot has already passed. Please choose a later slot.")

    whole_blocked = TableBlock.objects.filter(
        restaurant=restaurant, table__isnull=True, date=date
    ).filter(_block_overlap_q(start_dt.time(), end_dt.time())).exists()
    if whole_blocked:
        raise BookingError("The restaurant is closed for reservations at the selected date and time.")
    return start_dt, end_dt


def blocked_table_ids(restaurant, date, start_time, end_time):
    return set(
        TableBlock.objects.filter(restaurant=restaurant, table__isnull=False, date=date)
        .filter(_block_overlap_q(start_time, end_time))
        .values_list("table_id", flat=True)
    )


def busy_table_ids(restaurant, date, start_time, end_time, exclude_booking_pk=None):
    """Tables that hold a pending or confirmed booking that overlaps the window."""
    qs = Booking.objects.filter(
        restaurant=restaurant,
        date=date,
        status__in=ACTIVE_STATUSES,
        start_time__lt=end_time,
        end_time__gt=start_time,
    )
    if exclude_booking_pk:
        qs = qs.exclude(pk=exclude_booking_pk)
    return set(qs.values_list("table_id", flat=True))


def table_is_blocked(table, date, start_time, end_time):
    return TableBlock.objects.filter(
        Q(table=table) | Q(table__isnull=True, restaurant_id=table.restaurant_id),
        restaurant_id=table.restaurant_id,
        date=date,
    ).filter(_block_overlap_q(start_time, end_time)).exists()


def get_available_tables(restaurant, date, start_time, guests):
    """Return active tables that can seat `guests` and are free for the slot."""
    if not isinstance(guests, int) or guests < 1:
        raise BookingError("Number of guests must be at least 1.")
    start_dt, end_dt = booking_window(restaurant, date, start_time)
    unusable = blocked_table_ids(restaurant, date, start_dt.time(), end_dt.time())
    unusable |= busy_table_ids(restaurant, date, start_dt.time(), end_dt.time())
    tables = restaurant.tables.filter(is_active=True, capacity__gte=guests).order_by("capacity", "name")
    return [table for table in tables if table.pk not in unusable]


# ---------------------------------------------------------------------------
# Notifications (run after the database commit)
# ---------------------------------------------------------------------------
def _notify_new_booking(booking):
    notify(
        booking.customer,
        "Booking request sent",
        f"Your request at {booking.restaurant.name} on {booking.date:%d %b %Y} is waiting for the restaurant to confirm it.",
        reverse("bookings:detail", args=[booking.booking_id]),
    )
    notify(
        booking.restaurant.owner.user,
        "New booking request",
        f"{booking.customer.display_name} requested {booking.table.name} for {booking.guests} guests on {booking.date:%d %b %Y}.",
        reverse("owner_bookings:detail", args=[booking.booking_id]),
    )
    booking_emails.email_new_booking_customer(booking)
    booking_emails.email_new_booking_owner(booking)


def _notify_status(booking, title, message):
    notify(booking.customer, title, message, reverse("bookings:detail", args=[booking.booking_id]))
    booking_emails.email_status_change(booking, booking.cancellation_reason if booking.status == Booking.Status.CANCELLED else "")


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------
@transaction.atomic
def create_booking(*, customer, restaurant, table_id, date, start_time, guests, special_request=""):
    """Create a pending booking after a final server-side availability check."""
    # Lock the table row. On PostgreSQL a second transaction for the same
    # table waits here until the first one commits, then sees its booking.
    table = DiningTable.objects.select_for_update().filter(pk=table_id, restaurant=restaurant).first()
    if table is None:
        raise BookingError("The selected table does not belong to this restaurant.")

    start_dt, end_dt = booking_window(restaurant, date, start_time)

    if not table.is_active:
        raise BookingError(f"{table.name} is not in service right now. Please pick another table.")
    if table.capacity < guests:
        raise BookingError(f"{table.name} seats a maximum of {table.capacity} guests. Pick a table with enough seats.")

    start_t, end_t = start_dt.time(), end_dt.time()
    if table_is_blocked(table, date, start_t, end_t):
        raise BookingError(f"{table.name} is blocked for maintenance or a private event at this time.")
    if table.pk in busy_table_ids(restaurant, date, start_t, end_t):
        raise BookingError(
            f"Sorry, {table.name} was just reserved for this time slot. Please pick another table or time."
        )

    booking = Booking.objects.create(
        booking_id=generate_booking_id(),
        customer=customer,
        restaurant=restaurant,
        table=table,
        date=date,
        start_time=start_t,
        end_time=end_t,
        guests=guests,
        special_request=special_request.strip(),
        status=Booking.Status.PENDING,
    )
    transaction.on_commit(lambda: _notify_new_booking(booking))
    return booking


# ---------------------------------------------------------------------------
# Status changes
# ---------------------------------------------------------------------------
def _lock(booking):
    return (
        Booking.objects.select_for_update()
        .select_related("restaurant", "restaurant__owner__user", "customer", "table")
        .get(pk=booking.pk)
    )


@transaction.atomic
def confirm_booking(booking):
    """Owner accepts a pending booking."""
    booking = _lock(booking)
    if booking.status != Booking.Status.PENDING:
        raise BookingError("Only pending bookings can be confirmed.")
    if booking.start_at <= timezone.now():
        raise BookingError("This booking time has already passed.")

    clash = (
        Booking.objects.filter(
            table=booking.table,
            date=booking.date,
            status=Booking.Status.CONFIRMED,
            start_time__lt=booking.end_time,
            end_time__gt=booking.start_time,
        )
        .exclude(pk=booking.pk)
        .exists()
    )
    if clash:
        raise BookingError("Another confirmed booking already uses this table at this time.")

    booking.status = Booking.Status.CONFIRMED
    booking.save(update_fields=["status", "updated_at"])
    transaction.on_commit(lambda: _notify_status(booking, "Booking confirmed", f"Your table at {booking.restaurant.name} is confirmed."))
    return booking


@transaction.atomic
def reject_booking(booking, reason=""):
    """Owner rejects a pending booking. The table is freed."""
    booking = _lock(booking)
    if booking.status != Booking.Status.PENDING:
        raise BookingError("Only pending bookings can be rejected.")
    booking.status = Booking.Status.REJECTED
    booking.cancelled_by = Booking.CancelledBy.OWNER
    booking.cancellation_reason = (reason or "").strip()[:255]
    booking.save(update_fields=["status", "cancelled_by", "cancellation_reason", "updated_at"])
    transaction.on_commit(lambda: _notify_status(booking, "Booking rejected", f"{booking.restaurant.name} could not accept your booking."))
    return booking


@transaction.atomic
def cancel_booking(booking, by, reason=""):
    """Cancel a pending or confirmed booking.

    `by` is one of Booking.CancelledBy. Customers must respect the
    cancellation cutoff for confirmed bookings; owners and admins may cancel
    any time before the start.
    """
    booking = _lock(booking)
    if booking.status not in ACTIVE_STATUSES:
        raise BookingError("Only pending or confirmed bookings can be cancelled.")

    now = timezone.now()
    start_at = booking.start_at
    if start_at <= now:
        raise BookingError("This booking has already started and cannot be cancelled.")

    cutoff_hours = settings.BOOKING_CANCELLATION_CUTOFF_HOURS
    if by == Booking.CancelledBy.CUSTOMER and booking.status == Booking.Status.CONFIRMED:
        if now > start_at - timedelta(hours=cutoff_hours):
            raise BookingError(
                f"Confirmed bookings can be cancelled online only up to {cutoff_hours} hours before the booking time. "
                "Please contact the restaurant directly."
            )

    booking.status = Booking.Status.CANCELLED
    booking.cancelled_by = by
    booking.cancellation_reason = (reason or "").strip()[:255]
    booking.save(update_fields=["status", "cancelled_by", "cancellation_reason", "updated_at"])

    def _after():
        _notify_status(booking, "Booking cancelled", f"Your booking at {booking.restaurant.name} on {booking.date:%d %b %Y} was cancelled.")
        if by == Booking.CancelledBy.CUSTOMER:
            phone = booking.customer.phone or "no phone"
            notify(
                booking.restaurant.owner.user,
                "Booking cancelled by customer",
                f"{booking.customer.display_name} ({phone}) cancelled {booking.booking_id} for {booking.date:%d %b %Y}. The table is free again.",
                reverse("owner_bookings:detail", args=[booking.booking_id]),
            )
            booking_emails.email_customer_cancelled_to_owner(booking)

    transaction.on_commit(_after)
    return booking


@transaction.atomic
def complete_booking(booking):
    """Owner marks a confirmed booking as completed after it has started."""
    booking = _lock(booking)
    if booking.status != Booking.Status.CONFIRMED:
        raise BookingError("Only confirmed bookings can be marked as completed.")
    if booking.start_at > timezone.now():
        raise BookingError("You can mark a booking as completed only after its start time.")
    booking.status = Booking.Status.COMPLETED
    booking.save(update_fields=["status", "updated_at"])

    def _after():
        notify(
            booking.customer,
            "Visit completed",
            f"How was {booking.restaurant.name}? Leave a review for your visit.",
            reverse("reviews:create", args=[booking.booking_id]),
        )
        booking_emails.email_status_change(booking)

    transaction.on_commit(_after)
    return booking


def customer_can_cancel(booking):
    """Cancellation policy check used by templates."""
    if booking.status not in ACTIVE_STATUSES:
        return False
    now = timezone.now()
    if booking.start_at <= now:
        return False
    if booking.status == Booking.Status.CONFIRMED:
        cutoff = timedelta(hours=settings.BOOKING_CANCELLATION_CUTOFF_HOURS)
        return now <= booking.start_at - cutoff
    return True


def auto_complete_past_bookings():
    """Mark confirmed bookings whose end time has passed as completed.
    Returns the number of updated bookings."""
    now = timezone.now()
    today = timezone.localdate()
    qs = Booking.objects.select_related("restaurant", "customer", "table").filter(
        status=Booking.Status.CONFIRMED
    ).filter(Q(date__lt=today) | Q(date=today, end_time__lte=now.time()))
    count = 0
    for booking in qs:
        booking.status = Booking.Status.COMPLETED
        booking.save(update_fields=["status", "updated_at"])
        notify(
            booking.customer,
            "Visit completed",
            f"How was {booking.restaurant.name}? Leave a review for your visit.",
            reverse("reviews:create", args=[booking.booking_id]),
        )
        count += 1
    return count
