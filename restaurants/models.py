from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

# 10-digit Indian mobile number, starts with 6, 7, 8 or 9
phone_validator = RegexValidator(r"^[6-9]\d{9}$", "Enter a valid 10-digit Indian mobile number.")


gstin_validator = RegexValidator(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", "Enter a valid 15 character GSTIN.")


class Restaurant(models.Model):
    """One restaurant = one customer of your SaaS (one 'tenant')."""

    name = models.CharField(max_length=120)
    # Used in QR code links: /restaurant/<slug>/table/1/
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    logo = models.ImageField(upload_to="restaurant_logos/", blank=True)
    address = models.TextField()
    city = models.CharField(max_length=80, default="Delhi")
    phone = models.CharField(max_length=10, validators=[phone_validator])
    email = models.EmailField(blank=True)
    gstin = models.CharField(max_length=15, blank=True, validators=[gstin_validator])
    gst_rate = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("28"))])
    is_active = models.BooleanField(default=True)  # you can switch a restaurant off
    # Dine-in orders are accepted only within order_range_m metres of this point. 0 = no check.
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(Decimal("-90")), MaxValueValidator(Decimal("90"))],
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(Decimal("-180")), MaxValueValidator(Decimal("180"))],
    )
    order_range_m = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(2000)])

    @property
    def geofence_on(self):
        return self.order_range_m > 0 and self.latitude is not None and self.longitude is not None

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "restaurant"
            slug, n = base, 2
            while Restaurant.objects.filter(slug=slug).exists():
                slug = f"{base}-{n}"
                n += 1
            self.slug = slug
        super().save(*args, **kwargs)


class RestaurantUser(models.Model):
    """Links a login (User) to exactly ONE restaurant, with a role."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        STAFF = "staff", "Staff"

    # OneToOne: a user can belong to only one restaurant, so they can never reach another's data.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membership"
    )
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="members")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STAFF)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["restaurant", "role"])]

    def __str__(self):
        return f"{self.user} - {self.restaurant} ({self.role})"


class Subscription(models.Model):
    """The monthly plan of a restaurant."""

    class Plan(models.TextChoices):
        TRIAL = "trial", "Free trial"
        MONTHLY = "monthly", "Monthly"

    class Status(models.TextChoices):
        TRIAL = "trial", "Trial"
        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    restaurant = models.OneToOneField(
        Restaurant, on_delete=models.CASCADE, related_name="subscription"
    )
    plan = models.CharField(max_length=10, choices=Plan.choices, default=Plan.TRIAL)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.TRIAL)
    # Money is always DecimalField, never float.
    monthly_price = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)]
    )
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["status", "end_date"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="subscription_end_not_before_start",
            )
        ]

    def __str__(self):
        return f"{self.restaurant} - {self.get_status_display()} until {self.end_date}"

    @property
    def is_valid(self):
        """True while the restaurant is allowed to use the platform."""
        return (
            self.status in (self.Status.TRIAL, self.Status.ACTIVE)
            and self.end_date >= timezone.localdate()
        )

    @property
    def days_left(self):
        return max((self.end_date - timezone.localdate()).days, 0)

    @classmethod
    def start_trial(cls, restaurant, days=None):
        days = settings.TRIAL_DAYS if days is None else days
        today = timezone.localdate()
        return cls.objects.create(
            restaurant=restaurant,
            plan=cls.Plan.TRIAL,
            status=cls.Status.TRIAL,
            start_date=today,
            end_date=today + timedelta(days=days),
        )


class RestaurantQuerySet(models.QuerySet):
    def for_restaurant(self, restaurant):
        """Always use this to read data: Model.objects.for_restaurant(request.restaurant)."""
        return self.filter(restaurant=restaurant)


class RestaurantOwnedModel(models.Model):
    """
    Base class for everything a restaurant owns (menu items, tables, orders ...).
    Later phases inherit from this, so every row has a restaurant column.
    """

    restaurant = models.ForeignKey(
        Restaurant, on_delete=models.CASCADE, related_name="%(app_label)s_%(class)s_set"
    )

    objects = RestaurantQuerySet.as_manager()

    class Meta:
        abstract = True


# ===============================================================
# Phase 3: tables and QR codes
# ===============================================================
from django.core.validators import MaxValueValidator  # noqa: E402
from django.urls import reverse  # noqa: E402


class DiningTable(RestaurantOwnedModel):
    """One table in a restaurant. The table number is part of the QR link."""

    number = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(999)]
    )
    needs_cleaning = models.BooleanField(default=False)  # set when a guest's order is completed, cleared by staff
    label = models.CharField(
        max_length=40, blank=True, help_text="Optional, for example Window or Garden"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["restaurant", "number"], name="unique_table_number_per_restaurant"
            )
        ]

    def __str__(self):
        return f"{self.restaurant} - Table {self.number}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # every table always has its QR record
        QRCode.objects.get_or_create(
            restaurant=self.restaurant, table=self, kind=QRCode.Kind.TABLE
        )


class QRCode(RestaurantOwnedModel):
    """A QR code of a restaurant: one per table, plus one for takeaway."""

    class Kind(models.TextChoices):
        TABLE = "table", "Table"
        TAKEAWAY = "takeaway", "Takeaway"

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TABLE)
    table = models.OneToOneField(
        DiningTable, null=True, blank=True, on_delete=models.CASCADE, related_name="qr_code"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["restaurant"],
                condition=models.Q(kind="takeaway"),
                name="one_takeaway_qr_per_restaurant",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="table", table__isnull=False)
                    | models.Q(kind="takeaway", table__isnull=True)
                ),
                name="qr_kind_matches_table",
            ),
        ]

    def __str__(self):
        return f"{self.restaurant} - {self.get_kind_display()} QR"

    @property
    def path(self):
        if self.kind == self.Kind.TAKEAWAY:
            return reverse("restaurants:customer_takeaway", args=[self.restaurant.slug])
        return reverse(
            "restaurants:customer_table", args=[self.restaurant.slug, self.table.number]
        )

    @property
    def url(self):
        """The full address the customer's phone opens after scanning."""
        return settings.SITE_URL + self.path

    def url_for_request(self, request):
        """Use the address currently serving the restaurant dashboard.

        This matters on a LAN: SITE_URL may be localhost or an old IP, while
        the dashboard is being opened through the address phones can reach.
        """
        return request.build_absolute_uri(self.path)