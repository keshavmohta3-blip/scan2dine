from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Order, OrderItem

MAX_DAYS = 366


def parse_range(params):
    """Returns (first_day, last_day, label_key) from the URL. Bad or missing input means 'today'."""
    today = timezone.localdate()
    preset = params.get("range", "")
    if preset == "yesterday":
        day = today - timedelta(days=1)
        return day, day, "yesterday"
    if preset == "week":
        return today - timedelta(days=6), today, "week"
    if preset == "month":
        return today.replace(day=1), today, "month"
    try:
        first = datetime.strptime(params.get("from", ""), "%Y-%m-%d").date()
        last = datetime.strptime(params.get("to", ""), "%Y-%m-%d").date()
    except ValueError:
        return today, today, "today"
    if first > last:
        first, last = last, first
    last = min(last, today)  # nothing can have happened in the future
    first = max(first, last - timedelta(days=MAX_DAYS - 1))
    return first, last, "custom"


def build_report(restaurant, first, last):
    """All numbers for one restaurant between two local dates, both included."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(first, time.min), tz)
    end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min), tz)

    orders = Order.objects.filter(restaurant=restaurant, created_at__gte=start, created_at__lt=end)
    live = orders.exclude(status=Order.Status.CANCELLED)

    paid, unpaid = Order.PaymentStatus.PAID, Order.PaymentStatus.UNPAID
    totals = live.aggregate(
        count=Count("id"),
        sales=Sum("total"),
        paid=Sum("total", filter=Q(payment_status=paid)),
        unpaid=Sum("total", filter=Q(payment_status=unpaid)),
        cash=Sum("total", filter=Q(payment_method=Order.PaymentMethod.CASH)),
        upi=Sum("total", filter=Q(payment_method=Order.PaymentMethod.UPI)),
    )
    totals = {k: (v or 0) for k, v in totals.items()}
    totals["average"] = (totals["sales"] / totals["count"]).quantize(Decimal("0.01")) if totals["count"] else 0
    totals["cancelled"] = orders.filter(status=Order.Status.CANCELLED).count()

    days = list(
        live.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(count=Count("id"), sales=Sum("total"))
        .order_by("-day")
    )

    line_total = ExpressionWrapper(F("price") * F("quantity"), output_field=DecimalField(max_digits=12, decimal_places=2))
    top_dishes = list(
        OrderItem.objects.filter(
            order__restaurant=restaurant,
            order__created_at__gte=start,
            order__created_at__lt=end,
        )
        .exclude(order__status=Order.Status.CANCELLED)
        .values("name")
        .annotate(qty=Sum("quantity"), amount=Sum(line_total))
        .order_by("-qty", "name")[:10]
    )

    # shortcut: shows the latest 100 orders of the range, add paging when a restaurant needs more
    recent = list(orders.prefetch_related("items").order_by("-created_at")[:100])
    return {"totals": totals, "days": days, "top_dishes": top_dishes, "recent": recent}
