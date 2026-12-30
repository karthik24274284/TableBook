"""Shared helpers for the test suite (not part of the runtime app)."""
import os
import tempfile
from datetime import time, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from accounts.models import CustomerProfile, RestaurantOwner, User
from restaurants.models import BusinessHours, Cuisine, DiningTable, Restaurant

PASSWORD = "TestPass@123"
TEST_MEDIA_ROOT = os.path.join(tempfile.gettempdir(), "tablebook_test_media")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    MEDIA_ROOT=TEST_MEDIA_ROOT,
    SUPABASE_AUTH_ENABLED=False,
)
class BaseTestCase(TestCase):
    pass


def make_user(username, role=User.Roles.CUSTOMER, email=None, **extra):
    user = User.objects.create_user(
        username=username, email=email or f"{username}@example.com", password=PASSWORD, role=role, **extra
    )
    if role == User.Roles.CUSTOMER:
        CustomerProfile.objects.create(user=user)
    return user


def make_owner(username="owner", status=RestaurantOwner.Status.APPROVED):
    user = make_user(username, role=User.Roles.OWNER)
    return RestaurantOwner.objects.create(
        user=user, business_name=f"{username} Foods", contact_person="Test Owner",
        phone="+91 98765 43210", address="1 Main Road", city="Pune", state="MH", pincode="411001",
        status=status,
    )


def make_restaurant(owner=None, name="Spice Garden", status=Restaurant.Status.APPROVED, **extra):
    owner = owner or make_owner("owner_default")
    defaults = dict(
        restaurant_type=Restaurant.Type.RESTAURANT, description="A test restaurant.",
        address="12 Test Street", area="Koregaon Park", city="Pune", state="MH", pincode="411001",
        phone="+91 98765 43210", avg_cost_for_two=800, facilities=["ac", "parking"],
        slot_interval_minutes=60, booking_duration_minutes=90, advance_booking_days=30,
        status=status,
    )
    defaults.update(extra)
    restaurant = Restaurant.objects.create(owner=owner, name=name, **defaults)
    for day in range(7):
        BusinessHours.objects.create(
            restaurant=restaurant, day_of_week=day, open_time=time(11, 0), close_time=time(23, 0)
        )
    return restaurant


def add_tables(restaurant):
    t1 = DiningTable.objects.create(restaurant=restaurant, name="T1", capacity=2, location="indoor")
    t2 = DiningTable.objects.create(restaurant=restaurant, name="T2", capacity=4, location="indoor")
    t3 = DiningTable.objects.create(restaurant=restaurant, name="T3", capacity=6, location="outdoor")
    return t1, t2, t3


def cuisine(name="North Indian"):
    obj, _ = Cuisine.objects.get_or_create(name=name)
    return obj


def future_date(days=1):
    return timezone.localdate() + timedelta(days=days)


def png_upload(name="photo.png", colour=(200, 100, 50)):
    buffer = BytesIO()
    Image.new("RGB", (30, 30), colour).save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")
