from django.db.models import Prefetch

from .models import MenuCategory, MenuItem


def public_menu(restaurant):
    """What a customer sees: visible categories that have dishes, 2 database queries in total."""
    categories = (
        MenuCategory.objects.for_restaurant(restaurant)
        .filter(is_active=True)
        .prefetch_related(
            Prefetch("items", queryset=MenuItem.objects.filter(restaurant=restaurant))
        )
    )
    return [category for category in categories if category.items.all()]
