"""Tests for the reservation engine and customer booking views."""
from datetime import datetime, time, timedelta
from unittest import mock

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from core.test_utils import BaseTestCase, add_tables, future_date, make_owner, make_restaurant, make_user
from notifications.models import Notification
from restaurants.models import DiningTable, Restaurant, TableBlock

from .models import Booking, generate_booking_id
from .services import (
    BookingError,
    auto_complete_past_bookings,
    bookable_slots,
    cancel_booking,
    complete_booking,
    confirm_booking,
    create_booking,
    customer_can_cancel,
    default_booking_date_and_slots,
    generate_slots,
    get_available_tables,
    reject_booking,
)


def direct_booking(restaurant, table, customer, date, start=time(12, 0), end=time(13, 30), status=Booking.Status.CONFIRMED, guests=2):
    return Booking.objects.create(
        booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=table,
        date=date, start_time=start, end_time=end, guests=guests, status=status,
    )


class ReservationEngineTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.restaurant = make_restaurant(cls.owner)
        cls.t1, cls.t2, cls.t3 = add_tables(cls.restaurant)
        cls.inactive = DiningTable.objects.create(restaurant=cls.restaurant, name="Old4", capacity=4, is_active=False)
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")
        cls.date = future_date(1)

    def book(self, table, start=time(19, 0), guests=2, customer=None, restaurant=None, date=None):
        return create_booking(
            customer=customer or self.customer,
            restaurant=restaurant or self.restaurant,
            table_id=table.pk,
            date=date or self.date,
            start_time=start,
            guests=guests,
        )

    # ---- slots -----------------------------------------------------------
    def test_widget_opens_on_a_date_that_has_morning_slots(self):
        day = future_date(2)
        afternoon = timezone.make_aware(datetime.combine(day, time(16, 0)))
        date, slots = default_booking_date_and_slots(self.restaurant, today=day, now=afternoon)
        self.assertEqual(date, day + timedelta(days=1))
        self.assertTrue(any(slot.hour < 12 for slot in slots))
        self.assertEqual(slots[0], time(11, 0))

        morning = timezone.make_aware(datetime.combine(day, time(9, 0)))
        date, slots = default_booking_date_and_slots(self.restaurant, today=day, now=morning)
        self.assertEqual(date, day)
        self.assertEqual(slots[0], time(11, 0))

    def test_slots_follow_opening_hours_and_duration(self):
        slots = generate_slots(self.restaurant, self.date)
        # Open 11:00-23:00, 60-minute slots, 90-minute bookings: last start is 21:00.
        self.assertEqual(slots[0], time(11, 0))
        self.assertEqual(slots[-1], time(21, 0))
        self.assertIn(time(19, 0), slots)
        self.assertNotIn(time(22, 0), slots)

    def test_closed_day_has_no_slots_and_no_bookings(self):
        day = self.date.weekday()
        self.restaurant.business_hours.filter(day_of_week=day).update(is_closed=True)
        self.assertEqual(generate_slots(self.restaurant, self.date), [])
        self.assertEqual(bookable_slots(self.restaurant, self.date), [])
        with self.assertRaises(BookingError):
            self.book(self.t2)

    # ---- table selection ---------------------------------------------------
    def test_available_tables_filter_by_capacity_and_active(self):
        def ids(guests):
            return {t.pk for t in get_available_tables(self.restaurant, self.date, time(19, 0), guests)}

        self.assertEqual(ids(1), {self.t1.pk, self.t2.pk, self.t3.pk})
        self.assertEqual(ids(3), {self.t2.pk, self.t3.pk})
        self.assertEqual(ids(5), {self.t3.pk})
        self.assertEqual(ids(7), set())
        self.assertNotIn(self.inactive.pk, ids(1))

    def test_invalid_guest_count_raises(self):
        with self.assertRaises(BookingError):
            get_available_tables(self.restaurant, self.date, time(19, 0), 0)

    # ---- creating bookings -------------------------------------------------
    def test_create_booking_pending_with_unique_id_and_notifications(self):
        with self.captureOnCommitCallbacks(execute=True):
            b1 = self.book(self.t2)
            b2 = self.book(self.t2, start=time(21, 0))
        self.assertEqual(b1.status, Booking.Status.PENDING)
        self.assertTrue(b1.booking_id.startswith("TB-"))
        self.assertNotEqual(b1.booking_id, b2.booking_id)
        self.assertEqual(b1.end_time, time(20, 30))
        self.assertTrue(Notification.objects.filter(user=self.customer, title="Booking request sent").exists())
        self.assertTrue(Notification.objects.filter(user=self.owner.user, title="New booking request").exists())

    def test_overlapping_booking_on_same_table_is_rejected(self):
        self.book(self.t2, start=time(19, 0))               # 19:00 - 20:30
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(19, 0))           # same time
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(20, 0))           # 20:00 - 21:30 overlaps
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(18, 0))           # 18:00 - 19:30 overlaps
        self.assertEqual(Booking.objects.filter(table=self.t2).count(), 1)
        # The table is no longer offered for the overlapping slot.
        free = {t.pk for t in get_available_tables(self.restaurant, self.date, time(20, 0), 2)}
        self.assertNotIn(self.t2.pk, free)
        self.assertIn(self.t1.pk, free)
        # Another table at the same time is fine.
        other = self.book(self.t3, start=time(19, 0), guests=4)
        self.assertEqual(other.status, Booking.Status.PENDING)

    def test_adjacent_bookings_are_allowed(self):
        self.restaurant.slot_interval_minutes = 30
        self.restaurant.save(update_fields=["slot_interval_minutes"])
        self.book(self.t2, start=time(19, 0))               # 19:00 - 20:30
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(20, 0))           # overlaps until 21:30
        second = self.book(self.t2, start=time(20, 30))     # 20:30 - 22:00 touches exactly
        self.assertEqual(second.status, Booking.Status.PENDING)

    def test_pending_booking_holds_the_table(self):
        self.book(self.t2, start=time(19, 0))  # pending
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(19, 0), customer=self.customer2)

    def test_rejected_and_cancelled_bookings_free_the_table(self):
        b = self.book(self.t2)
        with self.captureOnCommitCallbacks(execute=True):
            reject_booking(b, reason="Private event")
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.REJECTED)
        self.assertEqual(b.cancellation_reason, "Private event")
        self.assertIn(self.t2, get_available_tables(self.restaurant, self.date, time(19, 0), 3))

        b2 = self.book(self.t2)
        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking(b2, by=Booking.CancelledBy.CUSTOMER, reason="Change of plan")
        b2.refresh_from_db()
        self.assertEqual(b2.status, Booking.Status.CANCELLED)
        self.assertEqual(b2.cancelled_by, Booking.CancelledBy.CUSTOMER)
        self.assertIn(self.t2, get_available_tables(self.restaurant, self.date, time(19, 0), 3))

    def test_capacity_checked_against_guests(self):
        with self.assertRaises(BookingError):
            self.book(self.t1, guests=3)     # T1 seats 2
        with self.assertRaises(BookingError):
            self.book(self.t3, guests=8)     # T3 seats 6
        ok = self.book(self.t3, guests=6)
        self.assertEqual(ok.guests, 6)

    def test_inactive_table_cannot_be_booked(self):
        with self.assertRaises(BookingError):
            self.book(self.inactive, guests=2)

    def test_time_outside_business_hours_is_rejected(self):
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(9, 0))     # before opening
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(22, 0))    # booking would end after closing
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(12, 30))   # not a generated slot

    def test_past_date_and_too_far_date_are_rejected(self):
        with self.assertRaises(BookingError):
            self.book(self.t2, date=future_date(-1))
        with self.assertRaises(BookingError):
            self.book(self.t2, date=future_date(31))  # advance limit is 30 days
        self.book(self.t2, date=future_date(30))       # exactly at the limit is fine

    def test_passed_slot_today_is_rejected(self):
        today = timezone.localdate()
        day = today.weekday()
        self.restaurant.business_hours.filter(day_of_week=day).update(open_time=time(0, 0), close_time=time(23, 59))
        self.restaurant.slot_interval_minutes = 15
        self.restaurant.booking_duration_minutes = 15
        self.restaurant.save()
        with self.assertRaises(BookingError):
            self.book(self.t2, start=time(0, 0), date=today)

    def test_table_of_another_restaurant_is_rejected(self):
        other_owner = make_owner("owner2")
        other = make_restaurant(other_owner, name="Other Place", city="Mumbai")
        other_table = DiningTable.objects.create(restaurant=other, name="X1", capacity=4)
        with self.assertRaises(BookingError):
            self.book(other_table)

    def test_unapproved_restaurant_cannot_be_booked(self):
        self.restaurant.status = Restaurant.Status.SUSPENDED
        self.restaurant.save(update_fields=["status"])
        with self.assertRaises(BookingError):
            self.book(self.t2)

    # ---- blocked tables / dates -------------------------------------------
    def test_blocked_table_is_not_offered_or_bookable(self):
        TableBlock.objects.create(restaurant=self.restaurant, table=self.t2, date=self.date, reason="Repair")
        free = {t.pk for t in get_available_tables(self.restaurant, self.date, time(19, 0), 3)}
        self.assertNotIn(self.t2.pk, free)
        self.assertIn(self.t3.pk, free)
        with self.assertRaises(BookingError):
            self.book(self.t2)
        # A block for one date does not affect another day.
        self.assertIn(self.t2, get_available_tables(self.restaurant, future_date(2), time(19, 0), 3))

    def test_timed_block_only_blocks_overlapping_slots(self):
        TableBlock.objects.create(
            restaurant=self.restaurant, table=self.t3, date=self.date,
            start_time=time(18, 0), end_time=time(20, 0), reason="Private party",
        )
        blocked_at_19 = {t.pk for t in get_available_tables(self.restaurant, self.date, time(19, 0), 3)}
        self.assertNotIn(self.t3.pk, blocked_at_19)
        blocked_at_17 = {t.pk for t in get_available_tables(self.restaurant, self.date, time(17, 0), 3)}
        self.assertNotIn(self.t3.pk, blocked_at_17)      # 17:00 - 18:30 overlaps the block
        free_at_21 = {t.pk for t in get_available_tables(self.restaurant, self.date, time(21, 0), 3)}
        self.assertIn(self.t3.pk, free_at_21)            # 21:00 - 22:30 does not overlap
        with self.assertRaises(BookingError):
            self.book(self.t3, start=time(19, 0), guests=3)

    def test_whole_restaurant_block_stops_all_bookings(self):
        day = future_date(3)
        TableBlock.objects.create(restaurant=self.restaurant, table=None, date=day, reason="Festival closed")
        with self.assertRaises(BookingError):
            get_available_tables(self.restaurant, day, time(19, 0), 2)
        with self.assertRaises(BookingError):
            self.book(self.t2, date=day)

    # ---- status changes ----------------------------------------------------
    def test_confirm_flow_and_invalid_transitions(self):
        b = self.book(self.t2)
        with self.captureOnCommitCallbacks(execute=True):
            confirm_booking(b)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CONFIRMED)
        self.assertTrue(Notification.objects.filter(user=self.customer, title="Booking confirmed").exists())
        with self.assertRaises(BookingError):
            confirm_booking(b)          # already confirmed
        with self.assertRaises(BookingError):
            reject_booking(b)           # cannot reject a confirmed booking
        with self.assertRaises(BookingError):
            complete_booking(b)         # booking has not started yet

    def test_complete_only_after_start_and_then_cannot_cancel(self):
        past = future_date(-1)
        b = direct_booking(self.restaurant, self.t2, self.customer, past, status=Booking.Status.CONFIRMED)
        with self.captureOnCommitCallbacks(execute=True):
            complete_booking(b)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.COMPLETED)
        self.assertTrue(Notification.objects.filter(user=self.customer, title="Visit completed").exists())
        with self.assertRaises(BookingError):
            complete_booking(b)
        with self.assertRaises(BookingError):
            cancel_booking(b, by=Booking.CancelledBy.CUSTOMER)

    def test_passed_pending_booking_cannot_be_confirmed_or_cancelled(self):
        b = direct_booking(self.restaurant, self.t2, self.customer, future_date(-1), status=Booking.Status.PENDING)
        with self.assertRaises(BookingError):
            confirm_booking(b)
        with self.assertRaises(BookingError):
            cancel_booking(b, by=Booking.CancelledBy.CUSTOMER)

    def test_customer_cutoff_policy_for_confirmed_bookings(self):
        b = direct_booking(self.restaurant, self.t1, self.customer, self.date, start=time(19, 0), end=time(20, 30))
        start_at = b.start_at

        # One hour before start: outside the 2-hour cutoff, the customer cannot cancel.
        with mock.patch("bookings.services.timezone.now", return_value=start_at - timedelta(hours=1)):
            self.assertFalse(customer_can_cancel(b))
            with self.assertRaises(BookingError):
                cancel_booking(b, by=Booking.CancelledBy.CUSTOMER)
            # The owner may still cancel shortly before the booking.
            with self.captureOnCommitCallbacks(execute=True):
                cancel_booking(b, by=Booking.CancelledBy.OWNER, reason="Kitchen issue")
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CANCELLED)
        self.assertEqual(b.cancelled_by, Booking.CancelledBy.OWNER)

        # Three hours before start: inside the policy, the customer can cancel.
        b2 = direct_booking(self.restaurant, self.t1, self.customer, self.date, start=time(19, 0), end=time(20, 30))
        with mock.patch("bookings.services.timezone.now", return_value=b2.start_at - timedelta(hours=3)):
            self.assertTrue(customer_can_cancel(b2))
            with self.captureOnCommitCallbacks(execute=True):
                cancel_booking(b2, by=Booking.CancelledBy.CUSTOMER)
        b2.refresh_from_db()
        self.assertEqual(b2.status, Booking.Status.CANCELLED)

    def test_pending_booking_can_be_cancelled_inside_cutoff(self):
        b = self.book(self.t2)
        with mock.patch("bookings.services.timezone.now", return_value=b.start_at - timedelta(minutes=30)):
            self.assertTrue(customer_can_cancel(b))
            with self.captureOnCommitCallbacks(execute=True):
                cancel_booking(b, by=Booking.CancelledBy.CUSTOMER)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.CANCELLED)

    def test_confirm_rechecks_confirmed_clash(self):
        # Inconsistent state: two pending bookings on the same table/time.
        b1 = self.book(self.t1, start=time(19, 0))
        b2 = direct_booking(
            self.restaurant, self.t1, self.customer2, self.date,
            start=time(19, 0), end=time(20, 30), status=Booking.Status.PENDING,
        )
        confirm_booking(b1)
        with self.assertRaises(BookingError):
            confirm_booking(b2)

    def test_auto_complete_past_bookings(self):
        past = future_date(-1)
        b = direct_booking(self.restaurant, self.t2, self.customer, past, status=Booking.Status.CONFIRMED)
        pending = direct_booking(self.restaurant, self.t3, self.customer2, past, status=Booking.Status.PENDING)
        future = direct_booking(self.restaurant, self.t1, self.customer, future_date(2), status=Booking.Status.CONFIRMED)
        count = auto_complete_past_bookings()
        self.assertEqual(count, 1)
        b.refresh_from_db()
        pending.refresh_from_db()
        future.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.COMPLETED)
        self.assertEqual(pending.status, Booking.Status.PENDING)
        self.assertEqual(future.status, Booking.Status.CONFIRMED)


class BookingViewTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.restaurant = make_restaurant(cls.owner)
        cls.t1, cls.t2, cls.t3 = add_tables(cls.restaurant)
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")
        cls.date = future_date(1)

    def setUp(self):
        self.client.force_login(self.customer)

    def _book_post(self, client, table, guests=3):
        return client.post(
            reverse("restaurants:book", args=[self.restaurant.slug]),
            {
                "date": self.date.isoformat(), "start_time": "19:00", "guests": guests,
                "table_id": table.pk, "special_request": "Window seat",
            },
        )

    def test_book_page_lists_only_suitable_free_tables(self):
        url = reverse("restaurants:book", args=[self.restaurant.slug])
        response = self.client.get(url, {"date": self.date.isoformat(), "time": "19:00", "guests": 3})
        self.assertEqual(response.status_code, 200)
        radio = 'name="table_id" value="%d"'
        self.assertContains(response, "T2")
        self.assertContains(response, "T3")
        self.assertNotContains(response, radio % self.t1.pk)   # T1 seats only 2

        # With a pending booking on T2, only T3 is offered for 3 guests.
        direct_booking(self.restaurant, self.t2, self.customer2, self.date, start=time(19, 0), end=time(20, 30), status=Booking.Status.PENDING)
        response = self.client.get(url, {"date": self.date.isoformat(), "time": "19:00", "guests": 3})
        self.assertContains(response, radio % self.t3.pk)
        self.assertNotContains(response, radio % self.t2.pk)

    def test_book_page_without_params_redirects_back(self):
        response = self.client.get(reverse("restaurants:book", args=[self.restaurant.slug]))
        self.assertRedirects(response, self.restaurant.get_absolute_url())

    def test_post_creates_booking_and_redirects_to_detail(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self._book_post(self.client, self.t2)
        booking = Booking.objects.get()
        self.assertRedirects(response, reverse("bookings:detail", args=[booking.booking_id]))
        self.assertEqual(booking.table, self.t2)
        self.assertEqual(booking.guests, 3)
        self.assertEqual(booking.special_request, "Window seat")
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_estimated_bill_shown_on_book_page_detail_and_email(self):
        self.restaurant.avg_cost_for_two = 1000
        self.restaurant.save(update_fields=["avg_cost_for_two"])
        url = reverse("restaurants:book", args=[self.restaurant.slug])
        response = self.client.get(url, {"date": self.date.isoformat(), "time": "19:00", "guests": 3})
        self.assertContains(response, "Estimated bill")
        self.assertContains(response, "\u20b91500")
        with self.captureOnCommitCallbacks(execute=True):
            response = self._book_post(self.client, self.t2, guests=3)
        booking = Booking.objects.get()
        self.assertEqual(booking.estimated_cost, 1500)
        detail = self.client.get(reverse("bookings:detail", args=[booking.booking_id]))
        self.assertContains(detail, "\u20b91500")
        self.assertTrue(any("Rs 1500" in m.body for m in mail.outbox))

    def test_contact_details_are_shared_both_ways_in_emails(self):
        self.customer.phone = "+91 90000 12345"
        self.customer.save(update_fields=["phone"])
        with self.captureOnCommitCallbacks(execute=True):
            booking = create_booking(
                customer=self.customer, restaurant=self.restaurant, table_id=self.t2.pk,
                date=self.date, start_time=time(19, 0), guests=2,
            )
        # The owner's request email carries the customer's phone and email.
        owner_mails = [m for m in mail.outbox if self.owner.user.email in m.to]
        self.assertTrue(any("+91 90000 12345" in m.body and self.customer.email in m.body for m in owner_mails))
        # The confirmation email to the customer carries the restaurant phone.
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            confirm_booking(booking)
        customer_mails = [m for m in mail.outbox if self.customer.email in m.to]
        self.assertTrue(any(self.restaurant.phone in m.body and self.restaurant.name in m.body for m in customer_mails))
        # If the customer cancels, the owner gets the customer's contact details again.
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking(booking, by=Booking.CancelledBy.CUSTOMER)
        owner_mails = [m for m in mail.outbox if self.owner.user.email in m.to]
        self.assertTrue(any("+91 90000 12345" in m.body and booking.booking_id in m.body for m in owner_mails))
        self.assertTrue(self.owner.user.notifications.filter(message__contains="+91 90000 12345").exists())

    def test_post_for_taken_table_shows_error_and_creates_nothing_extra(self):
        self._book_post(self.client, self.t2)
        self.client.force_login(self.customer2)
        response = self._book_post(self.client, self.t2)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "was just reserved")
        self.assertEqual(Booking.objects.count(), 1)

    def test_post_with_guests_more_than_capacity_shows_error(self):
        response = self._book_post(self.client, self.t2, guests=5)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Booking.objects.count(), 0)
        self.assertContains(response, "seats a maximum")

    def test_anonymous_cannot_book_and_owner_can_also_book(self):
        self.client.logout()
        url = reverse("restaurants:book", args=[self.restaurant.slug])
        response = self.client.get(url, {"date": self.date.isoformat(), "time": "19:00", "guests": 2})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.client.force_login(self.owner.user)
        response = self.client.get(url, {"date": self.date.isoformat(), "time": "19:00", "guests": 2})
        self.assertEqual(response.status_code, 200)

    def test_customer_cannot_view_or_cancel_other_customers_booking(self):
        booking = direct_booking(self.restaurant, self.t2, self.customer2, self.date, status=Booking.Status.PENDING)
        self.assertEqual(self.client.get(reverse("bookings:detail", args=[booking.booking_id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("bookings:cancel", args=[booking.booking_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("bookings:print", args=[booking.booking_id])).status_code, 404)

    def test_customer_booking_list_detail_cancel_and_print(self):
        booking = direct_booking(
            self.restaurant, self.t2, self.customer, self.date,
            start=time(19, 0), end=time(20, 30), status=Booking.Status.CONFIRMED,
        )
        list_response = self.client.get(reverse("bookings:list"))
        self.assertContains(list_response, booking.booking_id)
        detail = self.client.get(reverse("bookings:detail", args=[booking.booking_id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Cancel booking")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("bookings:cancel", args=[booking.booking_id]), {"reason": "Not coming"})
        self.assertRedirects(response, reverse("bookings:detail", args=[booking.booking_id]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        printed = self.client.get(reverse("bookings:print", args=[booking.booking_id]))
        self.assertContains(printed, booking.booking_id)

    def test_customer_cannot_cancel_inside_cutoff_via_view(self):
        booking = direct_booking(
            self.restaurant, self.t2, self.customer, self.date,
            start=time(19, 0), end=time(20, 30), status=Booking.Status.CONFIRMED,
        )
        with mock.patch("bookings.services.timezone.now", return_value=booking.start_at - timedelta(minutes=30)):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("bookings:cancel", args=[booking.booking_id]))
        self.assertEqual(response.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

    def test_customer_dashboard_loads(self):
        booking = direct_booking(self.restaurant, self.t2, self.customer, self.date, status=Booking.Status.PENDING)
        response = self.client.get(reverse("bookings:customer_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, booking.booking_id)

    def test_auto_complete_command(self):
        past = future_date(-1)
        b = direct_booking(self.restaurant, self.t2, self.customer, past, status=Booking.Status.CONFIRMED)
        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        call_command("complete_bookings", stdout=out)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.COMPLETED)
        self.assertIn("1", out.getvalue())
