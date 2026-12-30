"""Plain-text booking emails (customer and owner copies).

Contact details go both ways:
* the owner gets the customer's name, phone and email (new request and cancellation),
* the customer gets the restaurant's name, full address and phone.
"""
from .services import send_email


def _fmt_time(value):
    return value.strftime("%I:%M %p").lstrip("0")


def booking_summary(booking):
    r = booking.restaurant
    return (
        f"Booking ID : {booking.booking_id}\n"
        f"Restaurant : {r.name}, {r.address}, {r.area}, {r.city}\n"
        f"Phone      : {r.phone}\n"
        f"Table      : {booking.table.name} (seats {booking.table.capacity})\n"
        f"Date       : {booking.date:%A, %d %B %Y}\n"
        f"Time       : {_fmt_time(booking.start_time)} - {_fmt_time(booking.end_time)}\n"
        f"Guests     : {booking.guests}\n"
        f"Est. bill  : Rs {booking.estimated_cost} (approximate, pay at the restaurant)\n"
        f"Status     : {booking.get_status_display()}\n"
    )


def customer_contact(booking):
    c = booking.customer
    return (
        f"Customer   : {c.display_name} ({c.username})\n"
        f"Phone      : {c.phone or 'Not provided'}\n"
        f"Email      : {c.email or 'Not provided'}\n"
    )


def email_new_booking_customer(booking):
    send_email(
        f"Booking request received - {booking.booking_id}",
        f"Hi {booking.customer.display_name},\n\n"
        f"We received your table request at {booking.restaurant.name}. "
        f"The restaurant will confirm it shortly.\n\n{booking_summary(booking)}\n"
        f"Track it from your TableBook dashboard.\n"
        f"Questions? Call the restaurant at {booking.restaurant.phone}.\n",
        booking.customer.email,
    )


def email_new_booking_owner(booking):
    send_email(
        f"New booking request - {booking.booking_id}",
        f"Hello {booking.restaurant.name},\n\n"
        f"{booking.customer.display_name} requested a table.\n\n{booking_summary(booking)}\n"
        f"Customer contact:\n{customer_contact(booking)}\n"
        f"Open your owner dashboard to accept or reject it.\n"
        f"If the customer cancels later, call them on the number above to refill the table.\n",
        booking.restaurant.owner.user.email,
    )


def email_status_change(booking, note=""):
    intro = {
        "confirmed": (
            "Great news! Your table is confirmed. "
            f"To change or cancel, call {booking.restaurant.name} at {booking.restaurant.phone}."
        ),
        "rejected": "Sorry, the restaurant could not accept this booking.",
        "cancelled": "Your booking was cancelled.",
        "completed": "Thank you for dining with us. Please leave a review.",
    }.get(booking.status, f"Your booking status is now {booking.get_status_display()}.")
    extra = f"\nNote: {note}\n" if note else ""
    send_email(
        f"Booking {booking.get_status_display().lower()} - {booking.booking_id}",
        f"Hi {booking.customer.display_name},\n\n{intro}\n\n{booking_summary(booking)}{extra}\n"
        f"See details in your TableBook dashboard.\n",
        booking.customer.email,
    )


def email_customer_cancelled_to_owner(booking):
    send_email(
        f"Booking cancelled by customer - {booking.booking_id}",
        f"Hello {booking.restaurant.name},\n\n"
        f"{booking.customer.display_name} cancelled this booking. The table is free again.\n\n"
        f"{booking_summary(booking)}\n"
        f"Customer contact:\n{customer_contact(booking)}\n"
        f"Reason: {booking.cancellation_reason or 'Not given'}\n"
        f"Call the customer on the number above if you want to offer another slot.\n",
        booking.restaurant.owner.user.email,
    )
