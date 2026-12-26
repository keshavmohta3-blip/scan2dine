from decimal import Decimal

from django.db.models import Count, Max, Q, Sum

from .models import LoyaltyRedemption, Order

# shortcut: the same rules for every restaurant; turn them into restaurant settings if owners ask
RUPEES_PER_POINT = 10  # every Rs 10 paid earns 1 point
POINT_VALUE = Decimal("0.50")  # 1 point is worth Rs 0.50 off the bill


def points_value(points):
    return Decimal(points) * POINT_VALUE


def _orders(restaurant):
    """Orders that count for a customer: not cancelled, and the guest gave a phone number."""
    return Order.objects.filter(restaurant=restaurant).exclude(status=Order.Status.CANCELLED).exclude(customer_phone="")


def customer_rows(restaurant, search=""):
    """
    One row per phone number, most recent visitor first.
    Orders and points are worked out from the orders table, so nothing can drift out of step.
    shortcut: the guest's phone is typed in and not verified; fine while the owner redeems points by hand.
    """
    orders = _orders(restaurant)
    if search:
        orders = orders.filter(Q(customer_phone__contains=search) | Q(customer_name__icontains=search))
    grouped = orders.values("customer_phone").annotate(
        count=Count("id"),
        spent=Sum("total", filter=Q(payment_status=Order.PaymentStatus.PAID)),
        last=Max("created_at"),
    )
    names = dict(orders.order_by("created_at").values_list("customer_phone", "customer_name"))  # latest name wins
    used = dict(
        LoyaltyRedemption.objects.filter(restaurant=restaurant).values_list("phone").annotate(n=Sum("points"))
    )
    rows = []
    for g in grouped:
        phone, spent = g["customer_phone"], g["spent"] or Decimal("0")
        rows.append({
            "phone": phone, "name": names[phone], "orders": g["count"], "spent": spent, "last": g["last"],
            "points": max(int(spent // RUPEES_PER_POINT) - used.get(phone, 0), 0),
        })
    return sorted(rows, key=lambda r: r["last"], reverse=True)


def customer_row(restaurant, phone):
    rows = customer_rows(restaurant, phone)
    return next((r for r in rows if r["phone"] == phone), None)
