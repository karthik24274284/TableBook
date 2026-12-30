"""Tests for discovery pages, the availability API and owner management views."""
from datetime import time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from accounts.models import User
from bookings.models import Booking, generate_booking_id
from core.test_utils import (
    BaseTestCase,
    add_tables,
    cuisine,
    future_date,
    make_owner,
    make_restaurant,
    make_user,
    png_upload,
)
from reviews.models import Review

from .models import BusinessHours, DiningTable, MenuCategory, MenuItem, Restaurant, RestaurantImage, TableBlock


def add_review(restaurant, customer, rating, comment="Nice place"):
    booking = Booking.objects.create(
        booking_id=generate_booking_id(), customer=customer, restaurant=restaurant,
        table=restaurant.tables.first(), date=future_date(-3),
        start_time=time(12, 0), end_time=time(13, 30), guests=2, status=Booking.Status.COMPLETED,
    )
    return Review.objects.create(booking=booking, customer=customer, restaurant=restaurant, rating=rating, comment=comment)


class PublicDiscoveryTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.north = cuisine("North Indian")
        cls.chinese = cuisine("Chinese")
        cls.customer = make_user("cust1")

        cls.live = make_restaurant(cls.owner, name="Live Spice", city="Pune", area="Koregaon Park")
        cls.live.cuisines.set([cls.north])
        add_tables(cls.live)

        cls.dhaba = make_restaurant(
            cls.owner, name="Highway Dhaba", city="Delhi", area="Murthal Road",
            restaurant_type=Restaurant.Type.DHABA, avg_cost_for_two=400,
        )
        cls.dhaba.cuisines.set([cls.chinese])
        add_tables(cls.dhaba)

        cls.pending = make_restaurant(cls.owner, name="Pending Place", status=Restaurant.Status.PENDING)
        cls.suspended = make_restaurant(cls.owner, name="Suspended Place", status=Restaurant.Status.SUSPENDED)
        cls.pending_dhaba = make_restaurant(
            cls.owner, name="Unlisted Dhaba", city="Delhi", area="Murthal Road",
            restaurant_type=Restaurant.Type.DHABA, status=Restaurant.Status.PENDING,
        )

        add_review(cls.live, cls.customer, 5, "Wonderful food")
        add_review(cls.dhaba, cls.customer, 3, "Decent food")

    def test_only_approved_places_are_public(self):
        response = self.client.get(reverse("restaurants:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Live Spice")
        self.assertContains(response, "Highway Dhaba")
        self.assertNotContains(response, "Pending Place")
        self.assertNotContains(response, "Suspended Place")
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[self.pending.slug])).status_code, 404)
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[self.suspended.slug])).status_code, 404)

    def _names(self, response):
        return [r.name for r in response.context["restaurants"]]

    def test_search_and_filters(self):
        url = reverse("restaurants:list")
        self.assertEqual(self._names(self.client.get(url, {"q": "spice"})), ["Live Spice"])
        self.assertEqual(self._names(self.client.get(url, {"city": "Delhi"})), ["Highway Dhaba"])
        self.assertEqual(self._names(self.client.get(url, {"type": "dhaba"})), ["Highway Dhaba"])
        self.assertEqual(self._names(self.client.get(url, {"cuisine": "chinese"})), ["Highway Dhaba"])
        self.assertEqual(self._names(self.client.get(url, {"area": "murthal"})), ["Highway Dhaba"])
        self.assertEqual(self._names(self.client.get(url, {"min_rating": "4.5"})), ["Live Spice"])
        self.assertEqual(self._names(self.client.get(url, {"sort": "cost_low"})), ["Highway Dhaba", "Live Spice"])
        self.assertEqual(self._names(self.client.get(url, {"sort": "rating"})), ["Live Spice", "Highway Dhaba"])

    def test_availability_filter_shows_only_places_with_free_tables(self):
        day = future_date(1)
        # Fill every table of the dhaba for 19:00 with pending bookings.
        for table in self.dhaba.tables.all():
            Booking.objects.create(
                booking_id=generate_booking_id(), customer=self.customer, restaurant=self.dhaba,
                table=table, date=day, start_time=time(19, 0), end_time=time(20, 30),
                guests=2, status=Booking.Status.PENDING,
            )
        response = self.client.get(reverse("restaurants:list"), {
            "date": day.isoformat(), "time": "19:00", "guests": 3,
        })
        self.assertEqual(self._names(response), ["Live Spice"])
        # Only the approved places are considered, so filtering by Delhi returns nothing.
        response = self.client.get(reverse("restaurants:list"), {
            "city": "Delhi", "date": day.isoformat(), "time": "19:00", "guests": 3,
        })
        self.assertEqual(self._names(response), [])

    def test_detail_page_shows_menu_hours_reviews_and_booking_widget(self):
        category = MenuCategory.objects.create(restaurant=self.live, name="Starters")
        MenuItem.objects.create(category=category, name="Paneer Tikka", price=300, is_veg=True)
        response = self.client.get(self.live.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        for text in ["Live Spice", "Paneer Tikka", "Opening hours", "Guest reviews", "Book a table", "North Indian", "Wonderful food"]:
            self.assertContains(response, text)

    def test_availability_api(self):
        url = reverse("restaurants:availability", args=[self.live.slug])
        day = future_date(1)

        data = self.client.get(url, {"date": day.isoformat()}).json()
        self.assertTrue(data["ok"])
        self.assertIn({"value": "19:00", "label": "7:00 PM"}, data["slots"])

        data = self.client.get(url, {"date": day.isoformat(), "time": "19:00", "guests": 3}).json()
        self.assertTrue(data["ok"])
        self.assertEqual({t["name"] for t in data["tables"]}, {"T2", "T3"})
        self.assertEqual(data["end_time"], "8:30 PM")

        # A pending booking removes T2 from the API result.
        Booking.objects.create(
            booking_id=generate_booking_id(), customer=self.customer, restaurant=self.live,
            table=self.live.tables.get(name="T2"), date=day, start_time=time(19, 0),
            end_time=time(20, 30), guests=2, status=Booking.Status.PENDING,
        )
        data = self.client.get(url, {"date": day.isoformat(), "time": "19:00", "guests": 3}).json()
        self.assertEqual({t["name"] for t in data["tables"]}, {"T3"})

        # Invalid date.
        self.assertEqual(self.client.get(url, {"date": "not-a-date"}).status_code, 400)

        # Closed weekday returns no slots with a clear message.
        self.live.business_hours.filter(day_of_week=day.weekday()).update(is_closed=True)
        data = self.client.get(url, {"date": day.isoformat()}).json()
        self.assertEqual(data["slots"], [])
        self.assertIn("closed", data["message"].lower())


class OwnerManagementTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_owner("owner1")
        cls.other_owner = make_owner("owner2")
        cls.admin = make_user("admin1", role=User.Roles.ADMIN)
        cls.north = cuisine("North Indian")

    def setUp(self):
        self.client.force_login(self.owner.user)

    def _payload(self, **overrides):
        data = {
            "name": "New Cafe", "restaurant_type": "restaurant", "description": "Fresh cafe",
            "address": "9 Park Street", "area": "Camp", "city": "Pune", "state": "MH", "pincode": "411001",
            "phone": "+91 98765 43210", "email": "cafe@example.com",
            "cuisines": [self.north.pk], "facilities": ["ac", "wifi"], "avg_cost_for_two": "600",
            "slot_interval_minutes": "60", "booking_duration_minutes": "90", "advance_booking_days": "30",
        }
        data.update(overrides)
        return data

    def test_create_restaurant_is_pending_until_admin_approves(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("owner:restaurant_create"), self._payload())
        restaurant = Restaurant.objects.get(name="New Cafe")
        self.assertRedirects(response, reverse("owner:restaurant_detail", args=[restaurant.slug]))
        self.assertEqual(restaurant.status, Restaurant.Status.PENDING)
        self.assertEqual(restaurant.owner, self.owner)
        self.assertIn(self.north, restaurant.cuisines.all())
        self.assertEqual(restaurant.facilities, ["ac", "wifi"])
        self.assertTrue(self.admin.notifications.filter(title="New restaurant waiting for approval").exists())
        # Not visible publicly while pending.
        self.assertNotContains(self.client.get(reverse("restaurants:list")), "New Cafe")
        self.assertEqual(self.client.get(restaurant.get_absolute_url()).status_code, 404)

    def test_edit_rejected_restaurant_resubmits_for_approval(self):
        restaurant = make_restaurant(self.owner, name="Rejected Place", status=Restaurant.Status.REJECTED, admin_note="Bad photos")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("owner:restaurant_edit", args=[restaurant.slug]),
                self._payload(name="Rejected Place", description="Updated description"),
            )
        self.assertRedirects(response, reverse("owner:restaurant_detail", args=[restaurant.slug]))
        restaurant.refresh_from_db()
        self.assertEqual(restaurant.status, Restaurant.Status.PENDING)
        self.assertEqual(restaurant.admin_note, "")
        self.assertEqual(restaurant.description, "Updated description")

    def test_edit_approved_restaurant_keeps_it_live(self):
        restaurant = make_restaurant(self.owner, name="Live Place")
        self.client.post(
            reverse("owner:restaurant_edit", args=[restaurant.slug]),
            self._payload(name="Live Place", description="New text"),
        )
        restaurant.refresh_from_db()
        self.assertEqual(restaurant.status, Restaurant.Status.APPROVED)
        self.assertEqual(restaurant.description, "New text")

    def test_owner_manages_tables_menu_and_blocks(self):
        restaurant = make_restaurant(self.owner, name="Manage Place")
        tables_url = reverse("owner:tables", args=[restaurant.slug])

        response = self.client.post(tables_url, {"action": "add", "name": "T9", "capacity": 4, "location": "indoor", "is_active": "on"})
        self.assertRedirects(response, tables_url)
        table = restaurant.tables.get(name="T9")
        self.assertEqual(table.capacity, 4)

        # Duplicate table name is rejected.
        response = self.client.post(tables_url, {"action": "add", "name": "T9", "capacity": 2, "location": "indoor", "is_active": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(restaurant.tables.filter(name="T9").count(), 1)

        # Deactivate / activate.
        self.client.post(tables_url, {"action": "toggle", "table_id": table.pk})
        table.refresh_from_db()
        self.assertFalse(table.is_active)

        # Menu category and item.
        menu_url = reverse("owner:menu", args=[restaurant.slug])
        self.assertRedirects(
            self.client.post(menu_url, {"action": "add_category", "name": "Starters", "description": "", "display_order": "0"}),
            menu_url,
        )
        category = restaurant.menu_categories.get(name="Starters")
        response = self.client.post(
            reverse("owner:menu_item_create", args=[restaurant.slug]),
            {"category": category.pk, "name": "Samosa", "description": "Crisp", "price": "60", "is_veg": "on", "is_available": "on"},
        )
        self.assertRedirects(response, menu_url)
        item = MenuItem.objects.get(name="Samosa")
        self.assertEqual(str(item.price), "60.00")

        # Toggle item availability.
        self.client.post(menu_url, {"action": "toggle_item", "item_id": item.pk})
        item.refresh_from_db()
        self.assertFalse(item.is_available)

        # Block a table for a day.
        blocks_url = reverse("owner:blocks", args=[restaurant.slug])
        response = self.client.post(blocks_url, {
            "action": "add", "table": table.pk, "date": future_date(2).isoformat(),
            "start_time": "", "end_time": "", "reason": "Repair",
        })
        self.assertRedirects(response, blocks_url)
        block = TableBlock.objects.get(restaurant=restaurant)
        self.assertTrue(block.is_full_day)
        self.assertEqual(block.table, table)

        # Whole restaurant block without table.
        self.client.post(blocks_url, {
            "action": "add", "table": "", "date": future_date(3).isoformat(),
            "start_time": "", "end_time": "", "reason": "Festival",
        })
        self.assertTrue(restaurant.table_blocks.filter(table__isnull=True).exists())

        # Invalid block: end time without start time.
        response = self.client.post(blocks_url, {
            "action": "add", "table": table.pk, "date": future_date(4).isoformat(),
            "start_time": "", "end_time": "12:00", "reason": "Broken",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(restaurant.table_blocks.count(), 2)

    def test_cannot_delete_table_with_bookings(self):
        restaurant = make_restaurant(self.owner, name="Busy Place")
        table = add_tables(restaurant)[0]
        Booking.objects.create(
            booking_id=generate_booking_id(), customer=make_user("cust1"), restaurant=restaurant,
            table=table, date=future_date(1), start_time=time(19, 0), end_time=time(20, 30), guests=2,
        )
        response = self.client.post(
            reverse("owner:tables", args=[restaurant.slug]),
            {"action": "delete", "table_id": table.pk}, follow=True,
        )
        self.assertContains(response, "cannot be deleted")
        self.assertTrue(DiningTable.objects.filter(pk=table.pk).exists())

    def test_opening_hours_formset_updates_and_validates(self):
        restaurant = make_restaurant(self.owner, name="Hours Place")
        url = reverse("owner:hours", args=[restaurant.slug])
        self.assertEqual(self.client.get(url).status_code, 200)
        hours = list(restaurant.business_hours.order_by("day_of_week"))
        self.assertEqual(len(hours), 7)

        def post_data(open_time, close_time, closed_monday=False):
            data = {"hours-TOTAL_FORMS": "7", "hours-INITIAL_FORMS": "7", "hours-MIN_NUM_FORMS": "0", "hours-MAX_NUM_FORMS": "1000"}
            for i, h in enumerate(hours):
                data[f"hours-{i}-id"] = str(h.pk)
                data[f"hours-{i}-open_time"] = open_time
                data[f"hours-{i}-close_time"] = close_time
            if closed_monday:
                data["hours-0-is_closed"] = "on"
            return data

        # Invalid: closing before opening.
        response = self.client.post(url, post_data("10:00", "09:00"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(BusinessHours.objects.get(pk=hours[0].pk).open_time, time(11, 0))

        # Valid update, Monday closed.
        response = self.client.post(url, post_data("10:00", "22:00", closed_monday=True))
        self.assertRedirects(response, url)
        monday = BusinessHours.objects.get(pk=hours[0].pk)
        tuesday = BusinessHours.objects.get(pk=hours[1].pk)
        self.assertTrue(monday.is_closed)
        self.assertEqual(tuesday.open_time, time(10, 0))
        self.assertEqual(tuesday.close_time, time(22, 0))

    def test_image_upload_validation_cover_and_delete(self):
        restaurant = make_restaurant(self.owner, name="Photo Place")
        url = reverse("owner:images", args=[restaurant.slug])

        # Invalid file (not an image) is rejected.
        bad = SimpleUploadedFile("bad.png", b"this is not an image", content_type="image/png")
        response = self.client.post(url, {"action": "upload", "images": [bad], "caption": ""})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not a valid image")
        self.assertEqual(RestaurantImage.objects.count(), 0)

        # Valid image is stored.
        response = self.client.post(url, {"action": "upload", "images": [png_upload("one.png")], "caption": "Hall"})
        self.assertRedirects(response, url)
        image = RestaurantImage.objects.get(restaurant=restaurant)
        self.assertEqual(image.caption, "Hall")

        # Set as cover, then delete it (cover is cleared).
        self.client.post(url, {"action": "set_cover", "image_id": image.pk})
        restaurant.refresh_from_db()
        self.assertTrue(restaurant.cover_image.name.endswith(".png"))
        self.client.post(url, {"action": "delete", "image_id": image.pk})
        restaurant.refresh_from_db()
        self.assertFalse(RestaurantImage.objects.filter(pk=image.pk).exists())
        self.assertFalse(restaurant.cover_image)

    def test_owner_accepts_and_rejects_bookings(self):
        restaurant = make_restaurant(self.owner, name="Booking Place")
        t1, t2, _ = add_tables(restaurant)
        customer = make_user("cust1")
        day = future_date(1)
        pending1 = Booking.objects.create(
            booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=t1,
            date=day, start_time=time(19, 0), end_time=time(20, 30), guests=2, status=Booking.Status.PENDING,
        )
        pending2 = Booking.objects.create(
            booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=t2,
            date=day, start_time=time(19, 0), end_time=time(20, 30), guests=3, status=Booking.Status.PENDING,
        )

        # Accept the first request.
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("owner_bookings:action", args=[pending1.booking_id, "accept"]))
        self.assertRedirects(response, reverse("owner_bookings:detail", args=[pending1.booking_id]))
        pending1.refresh_from_db()
        self.assertEqual(pending1.status, Booking.Status.CONFIRMED)

        # Accepting again shows an error and keeps the status.
        response = self.client.post(reverse("owner_bookings:action", args=[pending1.booking_id, "accept"]), follow=True)
        self.assertContains(response, "Only pending bookings can be confirmed")

        # Reject the second request with a reason.
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("owner_bookings:action", args=[pending2.booking_id, "reject"]),
                {"reason": "Private event"},
            )
        pending2.refresh_from_db()
        self.assertEqual(pending2.status, Booking.Status.REJECTED)
        self.assertEqual(pending2.cancellation_reason, "Private event")

        # Booking list shows both.
        listing = self.client.get(reverse("owner_bookings:list"))
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, pending1.booking_id)
        self.assertContains(listing, pending2.booking_id)
        detail = self.client.get(reverse("owner_bookings:detail", args=[pending1.booking_id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, customer.email)

        # Pending bookings cannot be marked completed.
        pending3 = Booking.objects.create(
            booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=t2,
            date=future_date(-1), start_time=time(19, 0), end_time=time(20, 30), guests=2, status=Booking.Status.PENDING,
        )
        response = self.client.post(reverse("owner_bookings:action", args=[pending3.booking_id, "complete"]), follow=True)
        self.assertContains(response, "Only confirmed bookings can be marked as completed")

    def test_owner_dashboard_shows_quick_actions_and_accepts_pending_request(self):
        restaurant = make_restaurant(self.owner, name="Dashboard Place")
        table = add_tables(restaurant)[0]
        customer = make_user("cust2")
        booking = Booking.objects.create(
            booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=table,
            date=future_date(1), start_time=time(19, 0), end_time=time(20, 30), guests=2,
            status=Booking.Status.PENDING,
        )
        dash = self.client.get(reverse("owner:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, booking.booking_id)
        self.assertContains(dash, reverse("owner:menu_item_create", args=[restaurant.slug]))
        self.assertContains(dash, reverse("owner:tables", args=[restaurant.slug]))
        self.assertContains(dash, reverse("owner_bookings:action", args=[booking.booking_id, "accept"]))
        self.assertContains(dash, reverse("owner_bookings:action", args=[booking.booking_id, "reject"]))

        # Accept directly from the dashboard and come back to the dashboard.
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("owner_bookings:action", args=[booking.booking_id, "accept"]),
                {"next": reverse("owner:dashboard")},
            )
        self.assertRedirects(response, reverse("owner:dashboard"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

    def test_owner_pages_load(self):
        restaurant = make_restaurant(self.owner, name="Load Place")
        for url in [
            reverse("owner:dashboard"), reverse("owner:restaurants"),
            reverse("owner:restaurant_detail", args=[restaurant.slug]),
            reverse("owner:restaurant_edit", args=[restaurant.slug]),
            reverse("owner:images", args=[restaurant.slug]), reverse("owner:menu", args=[restaurant.slug]),
            reverse("owner:tables", args=[restaurant.slug]), reverse("owner:hours", args=[restaurant.slug]),
            reverse("owner:blocks", args=[restaurant.slug]), reverse("owner:reviews"),
            reverse("owner:profile"),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
