from django.db.models import Count, Q, Sum
from django.utils import timezone

from menu.models import MenuCategory, MenuItem
from orders.models import Order

from .models import DiningTable


def dashboard_stats(restaurant):
    """Counts for the dashboard. Every query is limited to this one restaurant."""
    items = MenuItem.objects.filter(restaurant=restaurant).aggregate(
        total=Count("id"),
        available=Count("id", filter=Q(is_available=True)),
    )
    categories = MenuCategory.objects.filter(restaurant=restaurant).count()
    tables = DiningTable.objects.filter(restaurant=restaurant).count()
    # "today" starts at midnight in the restaurant's own time zone (Asia/Kolkata)
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    today = Order.objects.filter(restaurant=restaurant, created_at__gte=midnight).exclude(
        status=Order.Status.CANCELLED
    ).aggregate(
        count=Count("id"),
        sales=Sum("total"),
        unpaid=Sum("total", filter=Q(payment_status=Order.PaymentStatus.UNPAID)),
    )
    waiting = Order.objects.filter(restaurant=restaurant, status=Order.Status.NEW).count()
    return {
        "orders_today": today["count"],
        "sales_today": today["sales"] or 0,
        "unpaid_today": today["unpaid"] or 0,
        "new_orders": waiting,
        "categories": categories,
        "dishes": items["total"],
        "available": items["available"],
        "sold_out": items["total"] - items["available"],
        "tables": tables,
        # setup checklist: what a new restaurant still has to do
        "steps": [
            ("Add a menu category", categories > 0, "menu:category_add"),
            ("Add your first dish", items["total"] > 0, "menu:item_add"),
            ("Add a table and download its QR code", tables > 0, "restaurants:tables"),
        ],
    }
