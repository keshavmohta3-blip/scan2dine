from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from restaurants.models import RestaurantOwnedModel


class MenuCategory(RestaurantOwnedModel):
    """A section of the menu, for example Starters or Drinks."""

    name = models.CharField(max_length=60)
    sort_order = models.PositiveIntegerField(default=0, help_text="Smaller numbers show first")
    is_active = models.BooleanField(default=True, help_text="Untick to hide it from customers")
    # Which part of the kitchen cooks this category, such as Tandoor or Bar. Empty = the main kitchen.
    station = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "menu categories"
        constraints = [
            # "Starters" and "starters" count as the same name inside one restaurant
            models.UniqueConstraint(
                Lower("name"), "restaurant", name="unique_category_name_per_restaurant"
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.restaurant})"


class MenuItem(RestaurantOwnedModel):
    """One food or drink item. Prices are always Decimal, never float."""

    class FoodType(models.TextChoices):
        VEG = "veg", "Veg"
        NON_VEG = "non_veg", "Non-veg"

    # PROTECT: a category that still has dishes cannot be deleted by accident
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=120)
    description = models.TextField(max_length=500, blank=True)
    price = models.DecimalField(
        max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    food_type = models.CharField(max_length=10, choices=FoodType.choices, default=FoodType.VEG)
    image = models.ImageField(upload_to="menu_items/", blank=True)
    # Sizes such as [{"name": "Half", "price": "120.00"}, ...]. Empty = one price. price then holds the lowest size.
    options = models.JSONField(default=list, blank=True)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["restaurant", "category"]),
            models.Index(fields=["restaurant", "is_available"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.price}"

    def clean(self):
        # a dish can only sit in a category of its OWN restaurant
        if self.category_id and self.restaurant_id and self.category.restaurant_id != self.restaurant_id:
            raise ValidationError({"category": "Choose one of your own categories."})
