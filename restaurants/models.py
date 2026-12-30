"""Restaurant, menu, table, opening-hours and blocking models."""
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count
from django.urls import reverse
from django.utils.text import slugify

from accounts.models import RestaurantOwner
from accounts.validators import validate_image


def unique_slug(model, value, instance_pk=None, max_length=170):
    base = slugify(value)[: max_length - 6] or "item"
    slug = base
    counter = 2
    while model.objects.filter(slug=slug).exclude(pk=instance_pk).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


class Cuisine(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True, blank=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Cuisine, self.name, self.pk, max_length=70)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Restaurant(models.Model):
    class Type(models.TextChoices):
        RESTAURANT = "restaurant", "Restaurant"
        DHABA = "dhaba", "Dhaba"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"

    FACILITY_CHOICES = [
        ("parking", "Parking"),
        ("ac", "Air Conditioned"),
        ("wifi", "Free Wi-Fi"),
        ("family", "Family Seating"),
        ("outdoor", "Outdoor Seating"),
        ("cards", "Card Payment"),
        ("delivery", "Home Delivery"),
        ("bar", "Bar"),
        ("music", "Live Music"),
        ("pure_veg", "Pure Veg"),
    ]

    owner = models.ForeignKey(RestaurantOwner, on_delete=models.CASCADE, related_name="restaurants")
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    restaurant_type = models.CharField(max_length=12, choices=Type.choices, default=Type.RESTAURANT, db_index=True)
    description = models.TextField(blank=True)
    address = models.CharField(max_length=255)
    area = models.CharField(max_length=120, db_index=True)
    city = models.CharField(max_length=80, db_index=True)
    state = models.CharField(max_length=80, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)

    cuisines = models.ManyToManyField(Cuisine, related_name="restaurants", blank=True)
    facilities = models.JSONField(default=list, blank=True)
    avg_cost_for_two = models.DecimalField(
        max_digits=8, decimal_places=2, default=500, validators=[MinValueValidator(0)]
    )
    cover_image = models.ImageField(upload_to="restaurants/covers/", blank=True, validators=[validate_image])

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    admin_note = models.CharField(max_length=255, blank=True)

    slot_interval_minutes = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(15), MaxValueValidator(240)],
        help_text="Gap between two bookable time slots, in minutes.",
    )
    booking_duration_minutes = models.PositiveSmallIntegerField(
        default=90, validators=[MinValueValidator(30), MaxValueValidator(360)],
        help_text="How long a table stays reserved for each booking, in minutes.",
    )
    advance_booking_days = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(1), MaxValueValidator(180)],
        help_text="How many days into the future customers can book.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["status", "city"], name="rest_status_city_idx"),
            models.Index(fields=["status", "restaurant_type"], name="rest_status_type_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Restaurant, self.name, self.pk)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("restaurants:detail", args=[self.slug])

    @property
    def is_live(self):
        return self.status == self.Status.APPROVED

    @property
    def facility_labels(self):
        labels = dict(self.FACILITY_CHOICES)
        return [labels.get(key, key) for key in (self.facilities or []) if key in labels]

    def rating_summary(self):
        agg = self.reviews.filter(is_hidden=False).aggregate(avg=Avg("rating"), count=Count("id"))
        return {"average": round(agg["avg"] or 0, 1), "count": agg["count"] or 0}

    def __str__(self):
        return f"{self.name} ({self.get_restaurant_type_display()}, {self.city})"


class RestaurantImage(models.Model):
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="restaurants/gallery/", validators=[validate_image])
    caption = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Image for {self.restaurant.name}"


class MenuCategory(models.Model):
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="menu_categories")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "name"], name="unique_menu_category_per_restaurant")
        ]

    def __str__(self):
        return f"{self.restaurant.name} - {self.name}"


class MenuItem(models.Model):
    category = models.ForeignKey(MenuCategory, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0)])
    image = models.ImageField(upload_to="menu/", blank=True, validators=[validate_image])
    is_veg = models.BooleanField(default=True)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["category"], name="menuitem_category_idx")]

    def __str__(self):
        return f"{self.name} ({self.price})"


class DiningTable(models.Model):
    class Location(models.TextChoices):
        INDOOR = "indoor", "Indoor"
        OUTDOOR = "outdoor", "Outdoor"
        ROOFTOP = "rooftop", "Rooftop"
        PRIVATE = "private", "Private room"

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="tables")
    name = models.CharField(max_length=60, help_text="For example: T1, Window Table, Family Booth")
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(50)])
    location = models.CharField(max_length=12, choices=Location.choices, default=Location.INDOOR)
    is_active = models.BooleanField(default=True, help_text="Uncheck for maintenance or retirement.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["capacity", "name"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "name"], name="unique_table_name_per_restaurant")
        ]

    def __str__(self):
        return f"{self.restaurant.name} - {self.name} ({self.capacity} seats)"


class BusinessHours(models.Model):
    DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="business_hours")
    day_of_week = models.PositiveSmallIntegerField(
        choices=list(enumerate(DAY_NAMES)), validators=[MaxValueValidator(6)]
    )
    open_time = models.TimeField(default="11:00")
    close_time = models.TimeField(default="23:00")
    is_closed = models.BooleanField(default=False)

    class Meta:
        ordering = ["day_of_week"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "day_of_week"], name="unique_hours_per_day")
        ]

    @property
    def day_name(self):
        return self.DAY_NAMES[self.day_of_week]

    def clean(self):
        if not self.is_closed and self.open_time and self.close_time and self.close_time <= self.open_time:
            raise ValidationError({"close_time": "Closing time must be after opening time."})

    def __str__(self):
        if self.is_closed:
            return f"{self.restaurant.name} - {self.day_name}: closed"
        return f"{self.restaurant.name} - {self.day_name}: {self.open_time:%H:%M}-{self.close_time:%H:%M}"


class TableBlock(models.Model):
    """Blocks a table (or the whole restaurant when table is empty) for a date,
    either all day or for a time range."""

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="table_blocks")
    table = models.ForeignKey(
        DiningTable, on_delete=models.CASCADE, related_name="blocks", null=True, blank=True,
        help_text="Leave empty to block the whole restaurant.",
    )
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "start_time"]
        indexes = [
            models.Index(fields=["restaurant", "date"], name="block_rest_date_idx"),
            models.Index(fields=["table", "date"], name="block_table_date_idx"),
        ]

    @property
    def is_full_day(self):
        return self.start_time is None or self.end_time is None

    def clean(self):
        errors = {}
        if self.table_id and self.restaurant_id and self.table.restaurant_id != self.restaurant_id:
            errors["table"] = "The table must belong to the selected restaurant."
        if (self.start_time is None) != (self.end_time is None):
            errors["end_time"] = "Set both start and end time, or leave both empty to block the full day."
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors["end_time"] = "End time must be after start time."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        target = self.table.name if self.table_id else "Whole restaurant"
        return f"{self.restaurant.name} - {target} on {self.date}"


class Favourite(models.Model):
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="favourites")
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="favourited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "restaurant"], name="unique_favourite_per_user")
        ]

    def __str__(self):
        return f"{self.user.username} likes {self.restaurant.name}"
