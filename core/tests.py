"""Tests for the home page and the admin panel."""
from datetime import time

from django.core import mail
from django.core.management import call_command
from django.urls import reverse

from accounts.models import RestaurantOwner, User
from bookings.models import Booking, generate_booking_id
from core.test_utils import PASSWORD, BaseTestCase, add_tables, future_date, make_owner, make_restaurant, make_user
from restaurants.models import Restaurant
from reviews.models import Complaint, Review


class HomePageTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        owner = make_owner("owner1")
        cls.live = make_restaurant(owner, name="Live Kitchen", city="Pune")
        cls.dhaba = make_restaurant(owner, name="Live Dhaba", city="Delhi", restaurant_type=Restaurant.Type.DHABA)
        cls.pending = make_restaurant(owner, name="Hidden Place", status=Restaurant.Status.PENDING)

    def test_home_page_shows_sections_and_only_live_places(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        for text in ["Popular restaurants", "Popular dhabas", "Featured locations", "How booking works", "What customers say", "Live Kitchen", "Live Dhaba"]:
            self.assertContains(response, text)
        self.assertNotContains(response, "Hidden Place")

    def test_public_info_pages_load_and_are_linked_in_footer(self):
        for name in ["about", "contact", "terms", "privacy"]:
            response = self.client.get(reverse(f"core:{name}"))
            self.assertEqual(response.status_code, 200, name)
        home = self.client.get(reverse("core:home"))
        for name in ["about", "contact", "terms", "privacy"]:
            url = reverse("core:" + name)
            self.assertContains(home, f'href="{url}"')


class AndhraPradeshSeedTests(BaseTestCase):
    def test_seed_ap_cities_adds_all_ap_cities_once(self):
        call_command("seed_ap_cities", verbosity=0)
        cities = set(Restaurant.objects.filter(status=Restaurant.Status.APPROVED).values_list("city", flat=True))
        for city in ["Visakhapatnam", "Vijayawada", "Guntur", "Tirupati", "Kurnool", "Rajahmundry", "Amaravati"]:
            self.assertIn(city, cities)
        self.assertEqual(len(cities), 45)
        venue_count = Restaurant.objects.count()
        call_command("seed_ap_cities", verbosity=0)
        self.assertEqual(Restaurant.objects.count(), venue_count)
        listing = self.client.get(reverse("restaurants:list"), {"city": "Vijayawada"})
        self.assertContains(listing, "Krishna Ruchulu")


class AdminPanelTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("admin1", role=User.Roles.ADMIN)
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")
        cls.owner = make_owner("owner1")
        cls.pending_owner = make_owner("owner2", status=RestaurantOwner.Status.PENDING)
        cls.rejected_owner = make_owner("owner3", status=RestaurantOwner.Status.REJECTED)
        cls.restaurant = make_restaurant(cls.owner, name="Approve Me", status=Restaurant.Status.PENDING)
        cls.t1, cls.t2, cls.t3 = add_tables(cls.restaurant)
        cls.live = make_restaurant(cls.owner, name="Already Live")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_all_admin_pages_load(self):
        for url in [
            reverse("adminpanel:dashboard"), reverse("adminpanel:owners"), reverse("adminpanel:restaurants"),
            reverse("adminpanel:customers"), reverse("adminpanel:bookings"), reverse("adminpanel:reviews"),
            reverse("adminpanel:complaints"), reverse("adminpanel:analytics"),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_dashboard_shows_platform_counts(self):
        response = self.client.get(reverse("adminpanel:dashboard"))
        self.assertEqual(response.context["stats"]["customers"], 2)
        self.assertEqual(response.context["stats"]["owners_pending"], 1)
        self.assertEqual(response.context["stats"]["restaurants_pending"], 1)
        self.assertEqual(response.context["stats"]["restaurants_live"], 1)

    def test_owner_approval_sends_email_and_notification(self):
        url = reverse("adminpanel:owner_action", args=[self.pending_owner.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {"action": "approve", "note": "Documents verified"})
        self.assertRedirects(response, reverse("adminpanel:owners"))
        self.pending_owner.refresh_from_db()
        self.assertEqual(self.pending_owner.status, RestaurantOwner.Status.APPROVED)
        self.assertEqual(self.pending_owner.admin_note, "Documents verified")
        self.assertIsNotNone(self.pending_owner.reviewed_at)
        self.assertTrue(self.pending_owner.user.notifications.filter(title="Business account approved").exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("approved", mail.outbox[0].subject.lower())
        self.assertEqual(mail.outbox[0].to, [self.pending_owner.user.email])

    def test_owner_rejection_and_resubmission(self):
        url = reverse("adminpanel:owner_action", args=[self.pending_owner.pk])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"action": "reject", "note": "Licence unclear"})
        self.pending_owner.refresh_from_db()
        self.assertEqual(self.pending_owner.status, RestaurantOwner.Status.REJECTED)
        self.assertEqual(self.pending_owner.admin_note, "Licence unclear")
        self.assertTrue(self.pending_owner.user.notifications.filter(title="Business account rejected").exists())
        self.assertEqual(len(mail.outbox), 1)

        # The owner corrects the details and applies again.
        self.client.force_login(self.pending_owner.user)
        response = self.client.post(reverse("owner:profile"), {
            "first_name": "Owner", "last_name": "Two", "email": self.pending_owner.user.email,
            "business_name": "owner2 Foods", "contact_person": "Owner Two", "phone": "+91 98765 43210",
            "address": "1 Main Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertRedirects(response, reverse("owner:profile"))
        self.pending_owner.refresh_from_db()
        self.assertEqual(self.pending_owner.status, RestaurantOwner.Status.PENDING)
        self.assertEqual(self.pending_owner.admin_note, "")

    def test_restaurant_approve_suspend_activate(self):
        url = reverse("adminpanel:restaurant_action", args=[self.restaurant.pk])

        # Before approval the listing is not public.
        self.assertEqual(self.client.get(self.restaurant.get_absolute_url()).status_code, 404)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"action": "approve", "note": ""})
        self.restaurant.refresh_from_db()
        self.assertEqual(self.restaurant.status, Restaurant.Status.APPROVED)
        self.assertContains(self.client.get(reverse("restaurants:list")), "Approve Me")
        self.assertEqual(self.client.get(self.restaurant.get_absolute_url()).status_code, 200)

        # Suspend: hidden from the public.
        self.client.post(url, {"action": "suspend", "note": "Hygiene complaint"})
        self.restaurant.refresh_from_db()
        self.assertEqual(self.restaurant.status, Restaurant.Status.SUSPENDED)
        listing = self.client.get(reverse("restaurants:list"))
        self.assertNotIn("Approve Me", [r.name for r in listing.context["restaurants"]])
        self.assertEqual(self.client.get(self.restaurant.get_absolute_url()).status_code, 404)

        # Activate again.
        self.client.post(url, {"action": "activate", "note": ""})
        self.restaurant.refresh_from_db()
        self.assertEqual(self.restaurant.status, Restaurant.Status.APPROVED)
        self.assertEqual(self.client.get(self.restaurant.get_absolute_url()).status_code, 200)
        titles = list(self.owner.user.notifications.values_list("title", flat=True))
        self.assertIn("Restaurant approved", titles)
        self.assertIn("Restaurant suspended", titles)
        self.assertIn("Restaurant reactivated", titles)

    def test_reject_restaurant_sets_note_and_notifies_owner(self):
        url = reverse("adminpanel:restaurant_action", args=[self.restaurant.pk])
        self.client.post(url, {"action": "reject", "note": "Photos are missing"})
        self.restaurant.refresh_from_db()
        self.assertEqual(self.restaurant.status, Restaurant.Status.REJECTED)
        self.assertEqual(self.restaurant.admin_note, "Photos are missing")
        self.assertTrue(self.owner.user.notifications.filter(title="Restaurant rejected").exists())

    def test_customer_toggle_blocks_and_restores_login(self):
        url = reverse("adminpanel:customer_toggle", args=[self.customer.pk])
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.client.logout()
        self.assertFalse(self.client.login(username="cust1", password=PASSWORD))

        self.client.force_login(self.admin)
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)
        self.client.logout()
        self.assertTrue(self.client.login(username="cust1", password=PASSWORD))

    def test_admin_can_cancel_booking(self):
        booking = Booking.objects.create(
            booking_id=generate_booking_id(), customer=self.customer, restaurant=self.live, table=self.t1,
            date=future_date(1), start_time=time(19, 0), end_time=time(20, 30), guests=2,
            status=Booking.Status.CONFIRMED,
        )
        listing = self.client.get(reverse("adminpanel:bookings"))
        self.assertContains(listing, booking.booking_id)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("adminpanel:booking_cancel", args=[booking.booking_id]),
                {"reason": "Duplicate request"},
            )
        self.assertRedirects(response, reverse("adminpanel:bookings"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertEqual(booking.cancelled_by, Booking.CancelledBy.ADMIN)
        self.assertEqual(booking.cancellation_reason, "Duplicate request")

    def test_review_moderation_hide_show_delete(self):
        past = future_date(-1)

        def make_review(rating, comment):
            booking = Booking.objects.create(
                booking_id=generate_booking_id(), customer=self.customer, restaurant=self.live,
                table=self.t1, date=past, start_time=time(12, 0), end_time=time(13, 30),
                guests=2, status=Booking.Status.COMPLETED,
            )
            return Review.objects.create(booking=booking, customer=self.customer, restaurant=self.live, rating=rating, comment=comment)

        review = make_review(1, "Rude staff, bad experience")
        url = reverse("adminpanel:review_action", args=[review.pk])

        self.client.post(url, {"action": "hide"})
        review.refresh_from_db()
        self.assertTrue(review.is_hidden)
        self.assertNotContains(self.client.get(self.live.get_absolute_url()), "Rude staff")
        self.assertTrue(self.customer.notifications.filter(title="Review hidden").exists())

        self.client.post(url, {"action": "show"})
        review.refresh_from_db()
        self.assertFalse(review.is_hidden)
        self.assertContains(self.client.get(self.live.get_absolute_url()), "Rude staff")

        self.client.post(url, {"action": "delete"})
        self.assertFalse(Review.objects.filter(pk=review.pk).exists())

    def test_analytics_page_has_summary_data(self):
        Booking.objects.create(
            booking_id=generate_booking_id(), customer=self.customer, restaurant=self.live, table=self.t1,
            date=future_date(1), start_time=time(19, 0), end_time=time(20, 30), guests=2,
        )
        response = self.client.get(reverse("adminpanel:analytics"))
        self.assertContains(response, "Platform analytics")
        self.assertEqual(response.context["summary"]["customers"], 2)
        self.assertEqual(response.context["summary"]["restaurants"], 2)
        self.assertEqual(response.context["summary"]["bookings"], 1)
        self.assertEqual(response.context["summary"]["owners"], 3)

    def test_superuser_is_admin(self):
        superuser = User.objects.create_superuser(username="root", email="root@example.com", password="RootPass@123")
        self.assertEqual(superuser.role, User.Roles.ADMIN)
        self.client.force_login(superuser)
        self.assertEqual(self.client.get(reverse("adminpanel:dashboard")).status_code, 200)
