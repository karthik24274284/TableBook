"""Tests for registration, login, profiles and role-based access."""
import re

from django.core import mail
from django.urls import reverse

from accounts.models import CustomerProfile, RestaurantOwner, User
from bookings.models import Booking, generate_booking_id
from core.test_utils import PASSWORD, BaseTestCase, add_tables, make_owner, make_restaurant, make_user


class RegistrationTests(BaseTestCase):
    def test_customer_registration_creates_profile_and_logs_in(self):
        response = self.client.post(reverse("accounts:register"), {
            "username": "newcust", "first_name": "New", "last_name": "Customer",
            "email": "newcust@example.com", "phone": "+91 90000 00001",
            "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
        })
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        user = User.objects.get(username="newcust")
        self.assertEqual(user.role, User.Roles.CUSTOMER)
        self.assertTrue(user.check_password("Str0ngPass@123"))
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_customer_registration_rejects_mismatched_passwords_and_duplicate_email(self):
        response = self.client.post(reverse("accounts:register"), {
            "username": "badpass", "email": "x@example.com",
            "password1": "Str0ngPass@123", "password2": "Different@123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="badpass").exists())

        make_user("existing", email="taken@example.com")
        response = self.client.post(reverse("accounts:register"), {
            "username": "another", "email": "taken@example.com",
            "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="another").exists())
        self.assertContains(response, "already exists")

    def test_owner_registration_creates_pending_owner_and_notifies_admin(self):
        admin = make_user("admin1", role=User.Roles.ADMIN)
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "newowner", "email": "owner@example.com", "phone": "+91 90000 00002",
            "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
            "business_name": "Test Kitchens", "contact_person": "Owner Name",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertRedirects(response, reverse("owner:dashboard"))
        user = User.objects.get(username="newowner")
        self.assertEqual(user.role, User.Roles.OWNER)
        profile = RestaurantOwner.objects.get(user=user)
        self.assertEqual(profile.status, RestaurantOwner.Status.PENDING)
        self.assertTrue(admin.notifications.filter(title="New owner application").exists())

    def test_owner_signup_with_customer_email_upgrades_the_same_account(self):
        customer = make_user("cust1", email="cust1@example.com")
        admin = make_user("admin1", role=User.Roles.ADMIN)
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "cust1owner", "email": "cust1@example.com", "phone": "+91 90000 00003",
            "password1": PASSWORD, "password2": PASSWORD,
            "business_name": "Same Account Kitchen", "contact_person": "Owner Name",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertRedirects(response, reverse("owner:dashboard"))
        customer.refresh_from_db()
        self.assertEqual(customer.role, User.Roles.OWNER)
        self.assertEqual(customer.username, "cust1owner")
        self.assertEqual(User.objects.filter(email="cust1@example.com").count(), 1)
        self.assertTrue(RestaurantOwner.objects.filter(user=customer, business_name="Same Account Kitchen").exists())
        self.assertTrue(CustomerProfile.objects.filter(user=customer).exists())
        self.assertTrue(admin.notifications.filter(title="New owner application").exists())
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"username": "cust1@example.com", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))

    def test_owner_signup_with_customer_email_needs_the_customer_password(self):
        customer = make_user("cust2", email="cust2@example.com")
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "cust2owner", "email": "cust2@example.com", "phone": "+91 90000 00004",
            "password1": "WrongPass@123", "password2": "WrongPass@123",
            "business_name": "Not Mine", "contact_person": "Someone",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "password is not correct")
        customer.refresh_from_db()
        self.assertEqual(customer.role, User.Roles.CUSTOMER)
        self.assertEqual(customer.username, "cust2")
        self.assertFalse(RestaurantOwner.objects.filter(user=customer).exists())

    def test_logged_in_customer_adds_owner_access_without_a_password(self):
        customer = make_user("cust3", email="cust3@example.com")
        self.client.force_login(customer)
        page = self.client.get(reverse("accounts:register_owner"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="password1"')
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "cust3", "email": "cust3@example.com", "phone": "+91 90000 00006",
            "first_name": "Cust", "last_name": "Three",
            "business_name": "Google Account Kitchen", "contact_person": "Cust Three",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertRedirects(response, reverse("owner:dashboard"))
        customer.refresh_from_db()
        self.assertEqual(customer.role, User.Roles.OWNER)
        self.assertEqual(customer.email, "cust3@example.com")
        self.assertTrue(RestaurantOwner.objects.filter(user=customer, business_name="Google Account Kitchen").exists())
        self.assertTrue(CustomerProfile.objects.filter(user=customer).exists())
        # The same session now opens the owner dashboard.
        self.assertEqual(self.client.get(reverse("owner:dashboard")).status_code, 200)

    def test_logged_in_customer_upgrade_keeps_the_account_email(self):
        customer = make_user("cust4", email="cust4@example.com")
        self.client.force_login(customer)
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "cust4", "email": "other@example.com", "phone": "+91 90000 00007",
            "business_name": "Email Guard Kitchen", "contact_person": "Cust Four",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertRedirects(response, reverse("owner:dashboard"))
        customer.refresh_from_db()
        self.assertEqual(customer.email, "cust4@example.com")

    def test_owner_visiting_register_owner_goes_to_dashboard(self):
        owner = make_owner("owner6")
        self.client.force_login(owner.user)
        response = self.client.get(reverse("accounts:register_owner"))
        self.assertRedirects(response, reverse("accounts:dashboard"), fetch_redirect_response=False)

    def test_owner_signup_rejects_email_of_an_existing_owner(self):
        owner = make_owner("owner5")
        response = self.client.post(reverse("accounts:register_owner"), {
            "username": "owner5new", "email": owner.user.email, "phone": "+91 90000 00005",
            "password1": PASSWORD, "password2": PASSWORD,
            "business_name": "Duplicate", "contact_person": "Someone",
            "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already has owner or admin access")

    def test_pending_owner_sees_status_page_and_cannot_add_restaurants(self):
        owner = make_owner("pendingowner", status=RestaurantOwner.Status.PENDING)
        self.client.force_login(owner.user)
        dash = self.client.get(reverse("owner:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "waiting for verification")
        response = self.client.get(reverse("owner:restaurant_create"))
        self.assertRedirects(response, reverse("owner:dashboard"))


class LoginAndRedirectTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = make_user("cust1")
        cls.owner = make_owner("owner1")
        cls.admin = make_user("admin1", role=User.Roles.ADMIN)

    def test_two_separate_login_pages_load(self):
        customer_login = self.client.get(reverse("accounts:login"))
        self.assertEqual(customer_login.status_code, 200)
        self.assertContains(customer_login, "Customer login")
        owner_login = self.client.get(reverse("owner:login"))
        self.assertEqual(owner_login.status_code, 200)
        self.assertContains(owner_login, "Hotel management login")

    def test_customer_login_goes_to_customer_dashboard(self):
        response = self.client.post(reverse("accounts:login"), {"username": "cust1", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))

    def test_owner_and_admin_use_the_hotel_management_login(self):
        response = self.client.post(reverse("owner:login"), {"username": "owner1", "password": PASSWORD})
        self.assertRedirects(response, reverse("owner:dashboard"))
        self.client.logout()

        response = self.client.post(reverse("owner:login"), {"username": "admin1", "password": PASSWORD})
        self.assertRedirects(response, reverse("adminpanel:dashboard"))

    def test_customer_login_accepts_owners_and_rejects_admins(self):
        response = self.client.post(reverse("accounts:login"), {"username": "owner1", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"username": "admin1", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "for customers only")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_hotel_login_page_rejects_customer_accounts(self):
        response = self.client.post(reverse("owner:login"), {"username": "cust1", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "owners and administrators only")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_email_address(self):
        response = self.client.post(reverse("accounts:login"), {"username": "cust1@example.com", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))

    def test_wrong_password_is_rejected(self):
        response = self.client.post(reverse("accounts:login"), {"username": "cust1", "password": "WrongPass@123"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_and_clears_session(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("core:home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class PasswordResetTests(BaseTestCase):
    def setUp(self):
        self.user = make_user("resetme", email="resetme@example.com")

    def test_reset_link_lets_user_set_a_new_password(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "resetme@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["resetme@example.com"])
        match = re.search(r"/accounts/password-reset/confirm/[^/\s]+/[^/\s]+/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        link = match.group(0)

        page = self.client.get(link, follow=True)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Set a new password")
        # Django moves the token into the session and redirects to the set-password URL.
        set_url = page.request["PATH_INFO"]
        response = self.client.post(set_url, {"new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123"})
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewStr0ng@123"))
        self.assertTrue(self.client.login(username="resetme", password="NewStr0ng@123"))

    def test_unknown_email_does_not_send_mail_or_leak_accounts(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_bad_reset_link_shows_invalid_message(self):
        response = self.client.get(reverse("accounts:password_reset_confirm", args=["abc", "bad-token"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This link is not valid")

    def test_login_pages_link_to_password_reset(self):
        for name in ["accounts:login", "owner:login"]:
            response = self.client.get(reverse(name))
            self.assertContains(response, reverse("accounts:password_reset"))


class AccessControlTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = make_user("cust1")
        cls.customer2 = make_user("cust2")
        cls.owner = make_owner("owner1")
        cls.other_owner = make_owner("owner2")
        cls.restaurant = make_restaurant(cls.owner, name="Owned Place")
        add_tables(cls.restaurant)
        cls.other_restaurant = make_restaurant(cls.other_owner, name="Other Place", city="Mumbai")
        cls.other_table = add_tables(cls.other_restaurant)[0]
        cls.admin = make_user("admin1", role=User.Roles.ADMIN)

    def test_anonymous_users_are_sent_to_the_matching_login_page(self):
        # Customer pages go to the customer login.
        for url in [reverse("bookings:customer_dashboard"), reverse("bookings:list"), reverse("accounts:profile")]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("accounts:login"), response.url, url)
        # Owner and admin pages go to the hotel management login.
        for url in [
            reverse("owner:dashboard"), reverse("owner:restaurants"), reverse("owner:profile"),
            reverse("owner_bookings:list"), reverse("adminpanel:dashboard"), reverse("adminpanel:owners"),
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("owner:login"), response.url, url)

    def test_customers_cannot_open_owner_or_admin_pages(self):
        self.client.force_login(self.customer)
        for url in [
            reverse("owner:dashboard"), reverse("owner:restaurants"), reverse("adminpanel:dashboard"),
            reverse("adminpanel:customers"), reverse("adminpanel:bookings"), reverse("adminpanel:analytics"),
        ]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_owners_can_use_customer_pages_but_not_admin_pages(self):
        self.client.force_login(self.owner.user)
        for url in [reverse("adminpanel:dashboard"), reverse("adminpanel:owners")]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in [reverse("bookings:customer_dashboard"), reverse("bookings:list"), reverse("accounts:profile")]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_admin_cannot_open_owner_management(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("owner:dashboard")).status_code, 403)

    def test_owner_cannot_touch_another_owners_restaurant(self):
        self.client.force_login(self.owner.user)
        for url in [
            reverse("owner:restaurant_edit", args=[self.other_restaurant.slug]),
            reverse("owner:restaurant_detail", args=[self.other_restaurant.slug]),
            reverse("owner:images", args=[self.other_restaurant.slug]),
            reverse("owner:menu", args=[self.other_restaurant.slug]),
            reverse("owner:tables", args=[self.other_restaurant.slug]),
            reverse("owner:hours", args=[self.other_restaurant.slug]),
            reverse("owner:blocks", args=[self.other_restaurant.slug]),
        ]:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        response = self.client.post(
            reverse("owner:tables", args=[self.other_restaurant.slug]),
            {"action": "add", "name": "HACK", "capacity": 4, "location": "indoor", "is_active": "on"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.other_restaurant.tables.filter(name="HACK").exists())

    def test_owner_cannot_act_on_another_owners_booking(self):
        booking = Booking.objects.create(
            booking_id=generate_booking_id(), customer=self.customer, restaurant=self.other_restaurant,
            table=self.other_table, date="2030-01-01", start_time="19:00", end_time="20:30", guests=2,
        )
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.get(reverse("owner_bookings:detail", args=[booking.booking_id])).status_code, 404)
        response = self.client.post(reverse("owner_bookings:action", args=[booking.booking_id, "accept"]))
        self.assertEqual(response.status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_profile_update_changes_user_and_profile(self):
        self.client.force_login(self.customer)
        response = self.client.post(reverse("accounts:profile"), {
            "first_name": "Updated", "last_name": "Name", "email": "updated@example.com",
            "phone": "+91 90000 11111", "city": "Delhi", "area": "Saket",
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        self.customer.refresh_from_db()
        profile = self.customer.customer_profile
        self.assertEqual(self.customer.first_name, "Updated")
        self.assertEqual(self.customer.email, "updated@example.com")
        self.assertEqual(profile.city, "Delhi")
        self.assertEqual(profile.area, "Saket")

    def test_profile_email_cannot_duplicate_another_account(self):
        self.client.force_login(self.customer)
        response = self.client.post(reverse("accounts:profile"), {
            "first_name": "", "last_name": "", "email": "cust2@example.com", "phone": "", "city": "", "area": "",
        })
        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "cust1@example.com")
