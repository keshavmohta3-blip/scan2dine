from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from restaurants.models import Restaurant


class SubscriptionPayment(models.Model):
    """Money a restaurant paid you for its monthly plan. Only you (the super admin) create these."""

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    days_added = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(366)], help_text="Days of service this payment buys"
    )
    paid_on = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_on", "-id"]
        indexes = [models.Index(fields=["paid_on"])]

    def __str__(self):
        return f"{self.restaurant} paid {self.amount} on {self.paid_on}"


class OnlinePayment(models.Model):
    """One Razorpay order. It turns into days of service exactly once, when the money is confirmed."""

    class Status(models.TextChoices):
        CREATED = "created", "Waiting for payment"
        PAID = "paid", "Paid"

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="online_payments")
    razorpay_order_id = models.CharField(max_length=40, unique=True)
    razorpay_payment_id = models.CharField(max_length=40, blank=True)
    amount = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0.01)])
    days = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=7, choices=Status.choices, default=Status.CREATED)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status="paid", paid_at__isnull=False) | models.Q(status="created", paid_at__isnull=True),
                name="online_payment_paid_at_only_when_paid",
            ),
        ]

    def __str__(self):
        return f"{self.restaurant} {self.amount} {self.status}"
