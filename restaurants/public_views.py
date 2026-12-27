from django.shortcuts import get_object_or_404, render
from menu.selectors import public_menu
from orders.payments import upi_id_for

from .decorators import block_reason
from .models import DiningTable, Restaurant


def _open_restaurant(slug):
    restaurant = get_object_or_404(Restaurant, slug=slug)
    return restaurant, block_reason(restaurant) is None


def _unavailable(request, restaurant):
    return render(
        request, "restaurants/customer_unavailable.html", {"restaurant": restaurant}, status=503
    )


def customer_table(request, slug, number):
    """Opened by scanning a table QR code. No login needed."""
    restaurant, is_open = _open_restaurant(slug)
    if not is_open:
        return _unavailable(request, restaurant)
    table = get_object_or_404(DiningTable, restaurant=restaurant, number=number, is_active=True)
    # remembered for the cart and checkout in later phases
    request.session["order_context"] = {
        "restaurant_id": restaurant.id, "mode": "dine_in", "table_number": table.number,
    }
    return render(
        request,
        "restaurants/customer_entry.html",
        {"restaurant": restaurant, "table": table, "geofence": restaurant.geofence_on, "categories": public_menu(restaurant),
         "has_upi": bool(upi_id_for(restaurant))},
    )


def customer_takeaway(request, slug):
    restaurant, is_open = _open_restaurant(slug)
    if not is_open:
        return _unavailable(request, restaurant)
    request.session["order_context"] = {
        "restaurant_id": restaurant.id, "mode": "takeaway", "table_number": None,
    }
    return render(
        request,
        "restaurants/customer_entry.html",
        {"restaurant": restaurant, "categories": public_menu(restaurant),
         "has_upi": bool(upi_id_for(restaurant))},
    )
