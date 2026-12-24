import re
from decimal import Decimal

from django.db import transaction
from django.db.models import Max

from menu.models import MenuItem
from restaurants.models import DiningTable, Restaurant

from .models import Order, OrderItem
from .payments import upi_id_for

MAX_LINES = 30  # different dishes in one order
MAX_QTY = 20  # of one dish
MAX_TOTAL = Decimal("50000")
PHONE = re.compile(r"^[6-9]\d{9}$")


class OrderError(Exception):
    def __init__(self, message, remove=()):
        super().__init__(message)
        self.message = message
        self.remove = list(remove)  # dish ids the page should drop from the cart


def _clean_lines(raw):
    if not isinstance(raw, list) or not raw:
        raise OrderError("Your cart is empty.")
    wanted = {}
    for line in raw:
        dish_id, qty = (line.get("id"), line.get("qty")) if isinstance(line, dict) else (None, None)
        # bool is a kind of int in Python, so True would otherwise pass as 1
        if type(dish_id) is not int or type(qty) is not int or not 1 <= qty <= MAX_QTY:
            raise OrderError(f"Each dish can be ordered 1 to {MAX_QTY} times.")
        wanted[dish_id] = wanted.get(dish_id, 0) + qty
    if len(wanted) > MAX_LINES or any(q > MAX_QTY for q in wanted.values()):
        raise OrderError(f"Please keep each dish to {MAX_QTY} and the order to {MAX_LINES} dishes.")
    return wanted


def place_order(restaurant, context, payload):
    """
    Builds an order. Prices and names come ONLY from our database; the browser
    sends just dish ids and quantities. Raises OrderError with a message for the customer.
    """
    if not context or context.get("restaurant_id") != restaurant.id:
        raise OrderError("Please scan the table QR code again to order.")

    name = str(payload.get("name") or "").strip()
    phone = str(payload.get("phone") or "").strip()
    note = str(payload.get("note") or "").strip()
    if not name or len(name) > 60:
        raise OrderError("Please enter your name (up to 60 letters).")
    if phone and not PHONE.match(phone):
        raise OrderError("Please enter a 10 digit mobile number, or leave it empty.")
    if len(note) > 200:
        raise OrderError("The note is too long (200 letters at most).")

    method = payload.get("payment_method") or Order.PaymentMethod.CASH
    if method not in Order.PaymentMethod.values:
        raise OrderError("Please choose Cash or UPI.")
    if method == Order.PaymentMethod.UPI and not upi_id_for(restaurant):
        raise OrderError("UPI is not available at this restaurant. Please choose Cash.")

    wanted = _clean_lines(payload.get("items"))

    table = None
    if context.get("mode") == Order.Mode.DINE_IN:
        table = DiningTable.objects.filter(
            restaurant=restaurant, number=context.get("table_number"), is_active=True
        ).first()
        if table is None:
            raise OrderError("This table is not available. Please ask our staff.")

    dishes = {
        d.id: d
        for d in MenuItem.objects.filter(
            restaurant=restaurant, id__in=wanted, is_available=True, category__is_active=True
        )
    }
    missing = [i for i in wanted if i not in dishes]
    if missing:
        raise OrderError(
            "Some dishes in your cart are no longer available. We removed them, please check your cart.",
            remove=missing,
        )

    total = sum((dishes[i].price * q for i, q in wanted.items()), Decimal("0"))
    if total > MAX_TOTAL:
        raise OrderError("This order is too big. Please call the restaurant.")

    with transaction.atomic():
        # lock the restaurant row so two customers cannot get the same order number
        Restaurant.objects.select_for_update().get(pk=restaurant.pk)
        last = Order.objects.filter(restaurant=restaurant).aggregate(m=Max("order_number"))["m"]
        order = Order.objects.create(
            restaurant=restaurant,
            order_number=(last or 0) + 1,
            mode=context["mode"],
            table=table,
            table_number=table.number if table else None,
            customer_name=name,
            customer_phone=phone,
            note=note,
            total=total,
            payment_method=method,
        )
        OrderItem.objects.bulk_create(
            OrderItem(
                order=order, menu_item=dishes[i], name=dishes[i].name,
                food_type=dishes[i].food_type, price=dishes[i].price, quantity=q,
            )
            for i, q in wanted.items()
        )
    return order
