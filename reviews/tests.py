"""Tests for reviews, complaints and moderation."""
from datetime import time

from django.urls import reverse

from bookings.models import Booking, generate_booking_id
from core.test_utils import BaseTestCase, add_tables, future_date, make_owner, make_restaurant, make_user
from accounts.models import User

from .models import Complaint, Review


class ReviewTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.restaurant = make_restaurant(cls.owner)
        add_tables(cls.restaurant)
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")

    def _booking(self, status, customer=None, days=-1):
        return Booking.objects.create(
            booking_id=generate_booking_id(), customer=customer or self.customer,
            restaurant=self.restaurant, table=self.restaurant.tables.first(),
            date=future_date(days), start_time=time(19, 0), end_time=time(20, 30),
            guests=2, status=status,
        )

    def setUp(self):
        self.client.force_login(self.customer)

    def test_review_requires_completed_booking(self):
        for status in [Booking.Status.PENDING, Booking.Status.CONFIRMED, Booking.Status.CANCELLED, Booking.Status.REJECTED]:
            booking = self._booking(status, days=1)
            response = self.client.get(reverse("reviews:create", args=[booking.booking_id]))
            self.assertRedirects(response, reverse("bookings:detail", args=[booking.booking_id]))
            self.assertEqual(Review.objects.count(), 0)

    def test_customer_cannot_review_another_customers_booking(self):
        booking = self._booking(Booking.Status.COMPLETED, customer=self.customer2)
        self.assertEqual(self.client.get(reverse("reviews:create", args=[booking.booking_id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("reviews:create", args=[booking.booking_id]), {"rating": "5"}).status_code, 404)

    def test_review_flow_publishes_review_and_notifies_owner(self):
        booking = self._booking(Booking.Status.COMPLETED)
        url = reverse("reviews:create", args=[booking.booking_id])
        self.assertEqual(self.client.get(url).status_code, 200)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {"rating": "5", "comment": "Great food and service"})
        self.assertRedirects(response, reverse("bookings:detail", args=[booking.booking_id]))

        review = Review.objects.get()
        self.assertEqual(review.booking, booking)
        self.assertEqual(review.customer, self.customer)
        self.assertEqual(review.restaurant, self.restaurant)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.comment, "Great food and service")
        self.assertTrue(self.owner.user.notifications.filter(title="New review received").exists())

        # Review appears on the public page and in the rating summary.
        page = self.client.get(self.restaurant.get_absolute_url())
        self.assertContains(page, "Great food and service")
        self.assertEqual(self.restaurant.rating_summary(), {"average": 5.0, "count": 1})

        # A second review for the same visit is blocked.
        response = self.client.post(url, {"rating": "1", "comment": "Changed my mind"})
        self.assertRedirects(response, reverse("bookings:detail", args=[booking.booking_id]))
        self.assertEqual(Review.objects.count(), 1)

    def test_invalid_rating_is_rejected(self):
        booking = self._booking(Booking.Status.COMPLETED)
        url = reverse("reviews:create", args=[booking.booking_id])
        response = self.client.post(url, {"rating": "6", "comment": "Too high"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Review.objects.count(), 0)
        response = self.client.post(url, {"rating": "", "comment": "No rating"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Review.objects.count(), 0)

    def test_rating_summary_uses_visible_reviews_only(self):
        self.client.post(reverse("reviews:create", args=[self._booking(Booking.Status.COMPLETED).booking_id]), {"rating": "5", "comment": "Superb"})
        self.client.force_login(self.customer2)
        self.client.post(reverse("reviews:create", args=[self._booking(Booking.Status.COMPLETED, customer=self.customer2).booking_id]), {"rating": "3", "comment": "Average"})
        self.assertEqual(self.restaurant.rating_summary(), {"average": 4.0, "count": 2})

        # Hidden reviews disappear from the public page and the average.
        Review.objects.filter(rating=5).update(is_hidden=True)
        self.assertEqual(self.restaurant.rating_summary(), {"average": 3.0, "count": 1})
        page = self.client.get(self.restaurant.get_absolute_url())
        self.assertNotContains(page, "Superb")
        self.assertContains(page, "Average")


class ComplaintTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.restaurant = make_restaurant(cls.owner)
        add_tables(cls.restaurant)
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")
        cls.admin = make_user("admin1", role=User.Roles.ADMIN)

    def test_customer_creates_complaint_and_admins_are_notified(self):
        self.client.force_login(self.customer)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("reviews:complaint_create"), {
                "subject": "Cold food", "message": "The main course arrived cold.",
                "restaurant": self.restaurant.pk, "booking": "",
            })
        self.assertRedirects(response, reverse("reviews:complaints"))
        complaint = Complaint.objects.get()
        self.assertEqual(complaint.user, self.customer)
        self.assertEqual(complaint.restaurant, self.restaurant)
        self.assertEqual(complaint.status, Complaint.Status.OPEN)
        self.assertTrue(self.admin.notifications.filter(title="New complaint received").exists())
        self.assertTrue(self.customer.notifications.filter(title="Complaint received").exists())
        listing = self.client.get(reverse("reviews:complaints"))
        self.assertContains(listing, "Cold food")

    def test_complaint_cannot_link_another_customers_booking(self):
        other_booking = Booking.objects.create(
            booking_id=generate_booking_id(), customer=self.customer2, restaurant=self.restaurant,
            table=self.restaurant.tables.first(), date=future_date(-1),
            start_time=time(19, 0), end_time=time(20, 30), guests=2,
        )
        self.client.force_login(self.customer)
        response = self.client.post(reverse("reviews:complaint_create"), {
            "subject": "Not mine", "message": "Trying to link another booking.",
            "restaurant": self.restaurant.pk, "booking": other_booking.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Complaint.objects.count(), 0)

    def test_customer_only_sees_own_complaints(self):
        Complaint.objects.create(user=self.customer2, subject="Other person's issue", message="Private")
        self.client.force_login(self.customer)
        response = self.client.get(reverse("reviews:complaints"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Other person's issue")

    def test_admin_responds_and_resolves_complaint(self):
        complaint = Complaint.objects.create(user=self.customer, restaurant=self.restaurant, subject="Issue", message="Details")
        self.client.force_login(self.admin)
        url = reverse("adminpanel:complaint_respond", args=[complaint.pk])

        # Resolving without a response is rejected.
        response = self.client.post(url, {"status": "resolved", "admin_response": ""}, follow=True)
        self.assertContains(response, "Write a response before closing the complaint")
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, Complaint.Status.OPEN)

        # Valid response resolves and notifies the customer.
        response = self.client.post(url, {"status": "resolved", "admin_response": "Sorry about this. A refund was issued."})
        self.assertRedirects(response, reverse("adminpanel:complaints"))
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, Complaint.Status.RESOLVED)
        self.assertIn("refund", complaint.admin_response)
        self.assertTrue(self.customer.notifications.filter(title__icontains="Resolved").exists())

        # The customer sees the reply.
        self.client.force_login(self.customer)
        listing = self.client.get(reverse("reviews:complaints"))
        self.assertContains(listing, "A refund was issued")

    def test_non_admins_cannot_manage_complaints(self):
        complaint = Complaint.objects.create(user=self.customer, subject="Issue", message="Details")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("adminpanel:complaints")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("adminpanel:complaint_respond", args=[complaint.pk]), {"status": "resolved", "admin_response": "x"}).status_code,
            403,
        )
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.get(reverse("adminpanel:complaints")).status_code, 403)
