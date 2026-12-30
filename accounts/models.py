"""User, CustomerProfile and RestaurantOwner models."""
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

from .validators import validate_image

phone_validator = RegexValidator(
    r"^[0-9+\-\s]{7,20}$", "Enter a valid phone number (7 to 20 digits)."
)


class User(AbstractUser):
    """One user table for all roles, selected with `role`."""

    class Roles(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        OWNER = "owner", "Restaurant Owner"
        ADMIN = "admin", "Administrator"

    role = models.CharField(max_length=16, choices=Roles.choices, default=Roles.CUSTOMER, db_index=True)
    phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[RegexValidator(r"^[0-9+\-\s]{7,20}$|^$", "Enter a valid phone number.")],
    )
    supabase_uid = models.UUIDField(
        null=True, blank=True, unique=True, editable=False,
        help_text="User id in Supabase Auth. Empty for accounts that use local Django login.",
    )

    def save(self, *args, **kwargs):
        # Superusers always act as administrators.
        if self.is_superuser:
            self.role = self.Roles.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_customer(self):
        # Owners can also book tables as customers with the same account.
        return self.role in (self.Roles.CUSTOMER, self.Roles.OWNER)

    @property
    def is_owner(self):
        return self.role == self.Roles.OWNER

    @property
    def is_admin_role(self):
        return self.role == self.Roles.ADMIN or self.is_superuser

    @property
    def display_name(self):
        full = self.get_full_name().strip()
        return full or self.username

    def dashboard_url(self):
        if self.is_admin_role:
            return reverse("adminpanel:dashboard")
        if self.is_owner:
            return reverse("owner:dashboard")
        return reverse("bookings:customer_dashboard")

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class CustomerProfile(models.Model):
    """Extra details for customers."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer_profile"
    )
    city = models.CharField(max_length=80, blank=True)
    area = models.CharField(max_length=120, blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True, validators=[validate_image])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user.username}"


class RestaurantOwner(models.Model):
    """Business details of an owner. An admin must approve before the owner
    can publish restaurants."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending verification"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owner_profile"
    )
    business_name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, validators=[phone_validator])
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80, db_index=True)
    state = models.CharField(max_length=80)
    pincode = models.CharField(max_length=10)
    id_document = models.ImageField(
        upload_to="owner_docs/", blank=True, null=True, validators=[validate_image],
        help_text="Optional business licence / ID image for verification.",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    admin_note = models.CharField(max_length=255, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED

    def __str__(self):
        return f"{self.business_name} ({self.get_status_display()})"
