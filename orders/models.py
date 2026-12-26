import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from restaurants.models import DiningTable, RestaurantOwnedModel


class Order(RestaurantOwnedModel):
    """One order placed by a customer. Names and prices are copied into it, so later menu changes never alter old orders."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        ACCEPTED = "accepted", "Accepted"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Mode(models.TextChoices):
        DINE_IN = "dine_in", "Dine-in"
        TAKEAWAY = "takeaway", "Takeaway"

    class PaymentMethod(models.TextChoices):
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Not paid"
        PAID = "paid", "Paid"

    order_number = models.PositiveIntegerField(help_text="1, 2, 3 ... counted inside one restaurant")
    # random link for the customer's status page; the order number alone can be guessed
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mode = models.CharField(max_length=10, choices=Mode.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    # SET_NULL: deleting a table must never delete the orders placed at it
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.SET_NULL)
    table_number = models.PositiveIntegerField(null=True, blank=True)
    customer_name = models.CharField(max_length=60)
    customer_phone = models.CharField(max_length=10, blank=True)
    note = models.CharField(max_length=200, blank=True)
    total = models.DecimalField(max_digits=9, decimal_places=2)
    payment_method = models.CharField(max_length=5, choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    payment_status = models.CharField(max_length=6, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["restaurant", "order_number"], name="unique_order_number_per_restaurant"
            ),
            models.CheckConstraint(
                condition=models.Q(total__gte=0), name="order_total_not_negative"
            ),
            # an order is paid exactly when it has a paid time
            models.CheckConstraint(
                condition=models.Q(payment_status="paid", paid_at__isnull=False)
                | models.Q(payment_status="unpaid", paid_at__isnull=True),
                name="order_paid_time_matches_status",
            ),
        ]
        indexes = [
            models.Index(fields=["restaurant", "status"]),
            models.Index(fields=["restaurant", "created_at"]),
        ]

    def __str__(self):
        return f"#{self.order_number} ({self.restaurant})"

    # The only allowed next step of each status. Cancel is allowed until the order is finished.
    NEXT_STATUS = {
        "new": "accepted",
        "accepted": "preparing",
        "preparing": "ready",
        "ready": "completed",
    }
    NEXT_LABEL = {
        "new": "Accept",
        "accepted": "Start preparing",
        "preparing": "Mark ready",
        "ready": "Complete",
    }

    @property
    def next_status(self):
        return self.NEXT_STATUS.get(self.status)

    @property
    def next_label(self):
        return self.NEXT_LABEL.get(self.status)

    @property
    def is_paid(self):
        return self.payment_status == self.PaymentStatus.PAID

    @property
    def can_cancel(self):
        return self.status in self.NEXT_STATUS

    @property
    def place_text(self):
        return f"Table {self.table_number}" if self.mode == self.Mode.DINE_IN else "Takeaway"


    LATE_AFTER_MINUTES = 15
    KITCHEN_STATUSES = ("new", "accepted", "preparing")

    @property
    def minutes_waiting(self):
        return int((timezone.now() - self.created_at).total_seconds() // 60)

    @property
    def is_late(self):
        # only while the kitchen still owes the food; a ready order waits for the guest, not the kitchen
        return self.status in self.KITCHEN_STATUSES and self.minutes_waiting >= self.LATE_AFTER_MINUTES


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    # SET_NULL: removing a dish from the menu must not break old orders
    menu_item = models.ForeignKey("menu.MenuItem", null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=80)
    food_type = models.CharField(max_length=10)
    price = models.DecimalField(max_digits=7, decimal_places=2)
    quantity = models.PositiveSmallIntegerField()
    # kitchen station copied from the dish's category when the order was placed; empty = main kitchen
    station = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["id"]

    @property
    def line_total(self):
        return self.price * self.quantity if self.price is not None else Decimal("0")

    def __str__(self):
        return f"{self.quantity} x {self.name}"


class PaymentSettings(models.Model):
    """How a restaurant gets paid. One row per restaurant, created when the owner saves the page."""

    restaurant = models.OneToOneField(
        "restaurants.Restaurant", on_delete=models.CASCADE, related_name="payment_settings"
    )
    upi_id = models.CharField(
        max_length=80,
        blank=True,
        validators=[
            RegexValidator(
                r"^[A-Za-z0-9.\-_]{2,64}@[A-Za-z][A-Za-z0-9]{1,63}$",
                "Enter a UPI ID like name@bank",
            )
        ],
        help_text="Leave empty to switch UPI off. Customers will then pay cash only.",
    )

    class Meta:
        verbose_name_plural = "payment settings"

    def __str__(self):
        return f"Payment settings ({self.restaurant})"



class DayClose(RestaurantOwnedModel):
    """The saved result of closing one day: what the system expected and what the owner counted in the drawer."""

    date = models.DateField()
    orders_count = models.PositiveIntegerField()
    sales = models.DecimalField(max_digits=12, decimal_places=2)
    cash_expected = models.DecimalField(max_digits=12, decimal_places=2)
    upi_received = models.DecimalField(max_digits=12, decimal_places=2)
    unpaid_count = models.PositiveIntegerField()
    unpaid_total = models.DecimalField(max_digits=12, decimal_places=2)
    cash_counted = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    closed_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL)
    closed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "date"], name="one_day_close_per_restaurant_day"),
            models.CheckConstraint(condition=models.Q(cash_counted__gte=0), name="day_close_counted_not_negative"),
        ]

    def __str__(self):
        return f"{self.restaurant} closed {self.date}"

    @property
    def difference(self):
        """Counted minus expected: negative = cash is short, positive = cash is over."""
        return self.cash_counted - self.cash_expected



class Reservation(RestaurantOwnedModel):
    """A table booked by phone or in person. Staff add and manage these; there is no public booking page yet."""

    class Status(models.TextChoices):
        BOOKED = "booked", "Booked"
        SEATED = "seated", "Seated"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No show"

    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=15)
    party_size = models.PositiveSmallIntegerField()
    starts_at = models.DateTimeField()
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.SET_NULL)
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.BOOKED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(party_size__gte=1, party_size__lte=50), name="reservation_party_size_1_to_50"
            ),
        ]

    def __str__(self):
        return f"{self.name} x{self.party_size} at {self.starts_at:%d %b %H:%M}"

    @property
    def is_overdue(self):
        """Booked, but the guests are more than 15 minutes late."""
        return self.status == self.Status.BOOKED and self.starts_at < timezone.now() - timedelta(minutes=15)



class LoyaltyRedemption(RestaurantOwnedModel):
    """Points a customer spent. Points earned are never stored: they are worked out from paid orders."""

    phone = models.CharField(max_length=10)
    points = models.PositiveIntegerField()
    note = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(points__gte=1), name="loyalty_redeem_at_least_one_point"),
        ]
        indexes = [models.Index(fields=["restaurant", "phone"])]

    def __str__(self):
        return f"{self.phone} redeemed {self.points}"



class InventoryItem(RestaurantOwnedModel):
    """A raw material the kitchen buys and uses (rice, paneer, oil). Its stock is never stored: it is the sum of its StockEntry rows."""

    class Unit(models.TextChoices):
        KG = "kg", "kg"
        GRAM = "g", "g"
        LITRE = "l", "litre"
        ML = "ml", "ml"
        PIECE = "pcs", "pieces"

    name = models.CharField(max_length=60)
    unit = models.CharField(max_length=3, choices=Unit.choices, default=Unit.KG)
    low_level = models.DecimalField(max_digits=10, decimal_places=3, default=0, help_text="Warn when stock is at or below this")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["restaurant", "name"], name="inventory_item_name_once_per_restaurant")]

    def __str__(self):
        return self.name


class StockEntry(RestaurantOwnedModel):
    """One change in stock: positive when stock comes in, negative when it goes out."""

    class Reason(models.TextChoices):
        OPENING = "opening", "Opening stock"
        BOUGHT = "bought", "Bought"
        USED = "used", "Used"
        WASTED = "wasted", "Wasted"
        RECOUNT = "recount", "Recount"

    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="entries")
    change = models.DecimalField(max_digits=10, decimal_places=3)
    reason = models.CharField(max_length=10, choices=Reason.choices)
    note = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=~models.Q(change=0), name="stock_entry_not_zero")]

    def __str__(self):
        return f"{self.item} {self.change:+}"



class Employee(RestaurantOwnedModel):
    """A person who works in the restaurant. Not the same as a login: a cook or cleaner needs no account."""

    name = models.CharField(max_length=60)
    job = models.CharField(max_length=40, blank=True)
    monthly_salary = models.DecimalField(max_digits=10, decimal_places=2)
    joined = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "name"], name="employee_name_once_per_restaurant"),
            models.CheckConstraint(condition=models.Q(monthly_salary__gte=0), name="employee_salary_not_negative"),
        ]

    def __str__(self):
        return self.name


class Attendance(RestaurantOwnedModel):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        HALF = "half", "Half day"
        ABSENT = "absent", "Absent"
        LEAVE = "leave", "Paid leave"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="marks")
    day = models.DateField()
    status = models.CharField(max_length=7, choices=Status.choices)

    class Meta:
        ordering = ["day"]
        constraints = [models.UniqueConstraint(fields=["employee", "day"], name="one_attendance_mark_per_day")]


class SalaryPayment(RestaurantOwnedModel):
    """Money given to an employee. `month` is the first day of the month it counts against."""

    class Kind(models.TextChoices):
        ADVANCE = "advance", "Advance"
        SALARY = "salary", "Salary"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="payments")
    month = models.DateField()
    kind = models.CharField(max_length=7, choices=Kind.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    note = models.CharField(max_length=100, blank=True)
    paid_on = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-paid_on", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="salary_payment_positive")]
