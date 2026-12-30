"""Tests for Supabase Auth mode. All Supabase calls are mocked."""
import io
from unittest import mock
from urllib import error

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from accounts import supabase_auth
from accounts.models import CustomerProfile, RestaurantOwner, User
from core.test_utils import PASSWORD, BaseTestCase, make_owner, make_user

SUPABASE_SETTINGS = dict(
    SUPABASE_AUTH_ENABLED=True,
    SUPABASE_URL="https://demo.supabase.co",
    SUPABASE_ANON_KEY="anon-key",
)
USER_ID = "11111111-1111-1111-1111-111111111111"


@override_settings(**SUPABASE_SETTINGS)
class SupabaseLoginTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = make_user("cust1", email="cust1@example.com")
        cls.owner = make_owner("owner1")
        cls.admin = make_user("admin1", role=User.Roles.ADMIN, email="admin1@example.com")

    def test_login_uses_supabase_and_links_the_local_user(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "cust1@example.com"}},
        ) as sign_in:
            response = self.client.post(reverse("accounts:login"), {"username": "cust1", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        sign_in.assert_called_once_with("cust1@example.com", PASSWORD)
        self.customer.refresh_from_db()
        self.assertEqual(str(self.customer.supabase_uid), USER_ID)

    def test_login_with_email_address(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "cust1@example.com"}},
        ):
            response = self.client.post(
                reverse("accounts:login"), {"username": "cust1@example.com", "password": PASSWORD}
            )
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))

    def test_owner_and_admin_use_the_hotel_management_login(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "owner1@example.com"}},
        ):
            response = self.client.post(reverse("owner:login"), {"username": "owner1", "password": PASSWORD})
        self.assertRedirects(response, reverse("owner:dashboard"))

    def test_customer_login_accepts_owner_accounts(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "owner1@example.com"}},
        ):
            response = self.client.post(reverse("accounts:login"), {"username": "owner1", "password": PASSWORD})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_supabase_error_is_shown_on_the_login_page(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            side_effect=supabase_auth.SupabaseAuthError("The username/email or password is not correct."),
        ):
            response = self.client.post(reverse("accounts:login"), {"username": "cust1", "password": "Wrong@123"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "password is not correct")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_first_supabase_login_creates_a_customer(self):
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "new@example.com"}},
        ):
            response = self.client.post(
                reverse("accounts:login"), {"username": "new@example.com", "password": PASSWORD}
            )
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        user = User.objects.get(email="new@example.com")
        self.assertEqual(user.role, User.Roles.CUSTOMER)
        self.assertEqual(str(user.supabase_uid), USER_ID)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_local_superuser_password_only_works_on_django_admin(self):
        User.objects.create_superuser(username="root", email="root@example.com", password=PASSWORD)
        with mock.patch.object(
            supabase_auth, "sign_in",
            side_effect=supabase_auth.SupabaseAuthError("The username/email or password is not correct."),
        ):
            response = self.client.post(reverse("accounts:login"), {"username": "root", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post("/django-admin/login/", {"username": "root", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)


@override_settings(**SUPABASE_SETTINGS)
class SupabaseRegistrationTests(BaseTestCase):
    def test_customer_signup_creates_supabase_auth_user(self):
        with mock.patch.object(
            supabase_auth, "sign_up",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "newcust@example.com"}},
        ) as sign_up:
            response = self.client.post(reverse("accounts:register"), {
                "username": "newcust", "first_name": "New", "last_name": "Customer",
                "email": "newcust@example.com", "phone": "+91 90000 00001",
                "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
            })
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        sign_up.assert_called_once_with(
            "newcust@example.com", "Str0ngPass@123", data={"username": "newcust"}
        )
        user = User.objects.get(username="newcust")
        self.assertEqual(str(user.supabase_uid), USER_ID)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_owner_signup_creates_pending_owner_in_supabase(self):
        admin = make_user("admin1", role=User.Roles.ADMIN)
        with mock.patch.object(
            supabase_auth, "sign_up",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "owner@example.com"}},
        ):
            response = self.client.post(reverse("accounts:register_owner"), {
                "username": "newowner", "email": "owner@example.com", "phone": "+91 90000 00002",
                "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
                "business_name": "Test Kitchens", "contact_person": "Owner Name",
                "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
            })
        self.assertRedirects(response, reverse("owner:dashboard"))
        user = User.objects.get(username="newowner")
        self.assertEqual(str(user.supabase_uid), USER_ID)
        profile = RestaurantOwner.objects.get(user=user)
        self.assertEqual(profile.status, RestaurantOwner.Status.PENDING)
        self.assertTrue(admin.notifications.filter(title="New owner application").exists())

    def test_signup_error_is_shown_on_the_form(self):
        with mock.patch.object(
            supabase_auth, "sign_up",
            side_effect=supabase_auth.SupabaseAuthError(
                "An account with this email already exists. Try logging in."
            ),
        ):
            response = self.client.post(reverse("accounts:register"), {
                "username": "newcust", "email": "taken@example.com",
                "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertFalse(User.objects.filter(username="newcust").exists())

    def test_owner_signup_with_customer_email_upgrades_using_supabase_password_check(self):
        customer = make_user("cust9", email="cust9@example.com")
        with mock.patch.object(
            supabase_auth, "sign_in",
            return_value={"access_token": "t", "user": {"id": USER_ID, "email": "cust9@example.com"}},
        ) as sign_in, mock.patch.object(supabase_auth, "sign_up") as sign_up:
            response = self.client.post(reverse("accounts:register_owner"), {
                "username": "cust9owner", "email": "cust9@example.com", "phone": "+91 90000 00009",
                "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
                "business_name": "Upgraded Kitchen", "contact_person": "Owner Name",
                "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
            })
        self.assertRedirects(response, reverse("owner:dashboard"))
        sign_in.assert_called_once_with("cust9@example.com", "Str0ngPass@123")
        sign_up.assert_not_called()
        customer.refresh_from_db()
        self.assertEqual(customer.role, User.Roles.OWNER)
        self.assertEqual(str(customer.supabase_uid), USER_ID)
        self.assertTrue(RestaurantOwner.objects.filter(user=customer).exists())
        self.assertTrue(CustomerProfile.objects.filter(user=customer).exists())

    def test_owner_signup_upgrade_rejects_wrong_supabase_password(self):
        customer = make_user("cust8", email="cust8@example.com")
        with mock.patch.object(
            supabase_auth, "sign_in",
            side_effect=supabase_auth.SupabaseAuthError("The username/email or password is not correct."),
        ) as sign_in, mock.patch.object(supabase_auth, "sign_up") as sign_up:
            response = self.client.post(reverse("accounts:register_owner"), {
                "username": "cust8owner", "email": "cust8@example.com", "phone": "+91 90000 00008",
                "password1": "WrongPass@123", "password2": "WrongPass@123",
                "business_name": "Not Mine", "contact_person": "Someone",
                "address": "5 Market Road", "city": "Pune", "state": "MH", "pincode": "411001",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "password is not correct")
        sign_in.assert_called_once_with("cust8@example.com", "WrongPass@123")
        sign_up.assert_not_called()
        customer.refresh_from_db()
        self.assertEqual(customer.role, User.Roles.CUSTOMER)
        self.assertFalse(RestaurantOwner.objects.filter(user=customer).exists())

    def test_signup_waits_for_email_confirmation(self):
        with mock.patch.object(
            supabase_auth, "sign_up",
            return_value={"user": {"id": USER_ID, "email": "newcust@example.com"}},
        ):
            response = self.client.post(reverse("accounts:register"), {
                "username": "newcust", "email": "newcust@example.com",
                "password1": "Str0ngPass@123", "password2": "Str0ngPass@123",
            })
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        user = User.objects.get(username="newcust")
        self.assertEqual(str(user.supabase_uid), USER_ID)


@override_settings(**SUPABASE_SETTINGS)
class SupabasePasswordTests(BaseTestCase):
    def test_password_change_uses_supabase(self):
        user = make_user("cust1")
        self.client.force_login(user)
        with mock.patch.object(
            supabase_auth, "sign_in", return_value={"access_token": "tok"}
        ) as sign_in, mock.patch.object(
            supabase_auth, "update_password", return_value={}
        ) as update_password:
            response = self.client.post(reverse("accounts:password_change"), {
                "old_password": PASSWORD,
                "new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123",
            })
        self.assertRedirects(response, reverse("accounts:dashboard"), fetch_redirect_response=False)
        sign_in.assert_called_once_with(user.email, PASSWORD)
        update_password.assert_called_once_with("tok", "NewStr0ng@123")
        self.assertIn("_auth_user_id", self.client.session)

    def test_password_change_rejects_a_wrong_old_password(self):
        user = make_user("cust1")
        self.client.force_login(user)
        with mock.patch.object(
            supabase_auth, "sign_in",
            side_effect=supabase_auth.SupabaseAuthError("The username/email or password is not correct."),
        ), mock.patch.object(supabase_auth, "update_password") as update_password:
            response = self.client.post(reverse("accounts:password_change"), {
                "old_password": "Wrong@123",
                "new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not correct")
        update_password.assert_not_called()

    def test_password_change_rejects_mismatched_passwords(self):
        user = make_user("cust1")
        self.client.force_login(user)
        with mock.patch.object(supabase_auth, "sign_in") as sign_in:
            response = self.client.post(reverse("accounts:password_change"), {
                "old_password": PASSWORD,
                "new_password1": "NewStr0ng@123", "new_password2": "Different@123",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "do not match")
        sign_in.assert_not_called()

    def test_password_reset_email_is_sent_by_supabase(self):
        make_user("resetme", email="resetme@example.com")
        with mock.patch.object(
            supabase_auth, "request_password_reset", return_value={}
        ) as request_reset:
            response = self.client.post(reverse("accounts:password_reset"), {"email": "resetme@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        request_reset.assert_called_once()
        email, redirect_to = request_reset.call_args.args
        self.assertEqual(email, "resetme@example.com")
        self.assertTrue(redirect_to.endswith("/accounts/password-reset/set/"))
        self.assertEqual(len(mail.outbox), 0)

    def test_password_reset_email_failure_is_shown(self):
        make_user("resetme", email="resetme@example.com")
        with mock.patch.object(
            supabase_auth, "request_password_reset",
            side_effect=supabase_auth.SupabaseAuthError("Too many attempts.", code="over_email_send_rate_limit"),
        ):
            response = self.client.post(reverse("accounts:password_reset"), {"email": "resetme@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not send the reset email")
        self.assertEqual(len(mail.outbox), 0)

    def test_unknown_email_does_not_call_supabase(self):
        with mock.patch.object(supabase_auth, "request_password_reset") as request_reset:
            response = self.client.post(reverse("accounts:password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        request_reset.assert_not_called()

    def test_reset_set_page_loads(self):
        response = self.client.get(reverse("accounts:password_reset_set"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Set a new password")

    def test_reset_set_page_updates_the_password(self):
        with mock.patch.object(supabase_auth, "update_password", return_value={}) as update_password:
            response = self.client.post(reverse("accounts:password_reset_set"), {
                "access_token": "reset-token",
                "new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123",
            })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        update_password.assert_called_once_with("reset-token", "NewStr0ng@123")

    def test_reset_set_page_needs_a_valid_link(self):
        with mock.patch.object(supabase_auth, "update_password") as update_password:
            response = self.client.post(reverse("accounts:password_reset_set"), {
                "new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not valid")
        update_password.assert_not_called()

    def test_reset_set_page_shows_a_supabase_error(self):
        with mock.patch.object(
            supabase_auth, "update_password",
            side_effect=supabase_auth.SupabaseAuthError("This link is not valid or it has expired."),
        ):
            response = self.client.post(reverse("accounts:password_reset_set"), {
                "access_token": "old-token",
                "new_password1": "NewStr0ng@123", "new_password2": "NewStr0ng@123",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not valid or it has expired")


class SupabaseClientTests(BaseTestCase):
    @override_settings(**SUPABASE_SETTINGS)
    def test_invalid_credentials_error_is_mapped_to_a_friendly_message(self):
        body = b'{"error_code":"invalid_credentials","msg":"Invalid login credentials"}'
        http_error = error.HTTPError(
            "https://demo.supabase.co/auth/v1/token", 400, "Bad Request", None, io.BytesIO(body)
        )
        with mock.patch("accounts.supabase_auth.request.urlopen", side_effect=http_error):
            with self.assertRaises(supabase_auth.SupabaseAuthError) as ctx:
                supabase_auth.sign_in("a@example.com", "wrong")
        self.assertIn("not correct", str(ctx.exception))

    @override_settings(**SUPABASE_SETTINGS)
    def test_network_error_is_mapped_to_a_friendly_message(self):
        with mock.patch(
            "accounts.supabase_auth.request.urlopen", side_effect=error.URLError("no network")
        ):
            with self.assertRaises(supabase_auth.SupabaseAuthError) as ctx:
                supabase_auth.sign_in("a@example.com", "secret")
        self.assertIn("Could not reach the login service", str(ctx.exception))


@override_settings(**SUPABASE_SETTINGS)
class SyncDemoAuthCommandTests(BaseTestCase):
    def test_command_links_demo_accounts(self):
        customer = make_user("priya", email="priya@example.com")
        with mock.patch.object(
            supabase_auth, "ensure_user", return_value=(USER_ID, True)
        ) as ensure_user:
            call_command("sync_demo_auth", stdout=io.StringIO())
        ensure_user.assert_called_once_with(
            "priya@example.com", "Customer@123", {"username": "priya"}
        )
        customer.refresh_from_db()
        self.assertEqual(str(customer.supabase_uid), USER_ID)


@override_settings(**SUPABASE_SETTINGS)
class SupabaseGoogleTests(BaseTestCase):
    def test_google_login_redirects_to_supabase_authorize_url(self):
        with mock.patch.object(
            supabase_auth, "oauth_authorize_url",
            return_value="https://demo.supabase.co/auth/v1/authorize?provider=google",
        ) as build:
            response = self.client.get(reverse("accounts:google_login"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("authorize", response["Location"])
        build.assert_called_once()

    def test_google_complete_links_existing_user(self):
        user = make_user("cust1", email="cust1@example.com")
        with mock.patch.object(
            supabase_auth, "get_user",
            return_value={"id": USER_ID, "email": "cust1@example.com"},
        ):
            response = self.client.post(reverse("accounts:google_complete"), {"access_token": "google-token"})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        user.refresh_from_db()
        self.assertEqual(str(user.supabase_uid), USER_ID)
        self.assertIn("_auth_user_id", self.client.session)

    def test_google_complete_creates_new_customer(self):
        with mock.patch.object(
            supabase_auth, "get_user",
            return_value={"id": USER_ID, "email": "newgoogle@example.com"},
        ):
            response = self.client.post(reverse("accounts:google_complete"), {"access_token": "google-token"})
        self.assertRedirects(response, reverse("bookings:customer_dashboard"))
        user = User.objects.get(email="newgoogle@example.com")
        self.assertEqual(user.role, User.Roles.CUSTOMER)
        self.assertEqual(str(user.supabase_uid), USER_ID)
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_google_complete_rejects_missing_token(self):
        response = self.client.post(reverse("accounts:google_complete"), {})
        self.assertEqual(response.status_code, 302)
