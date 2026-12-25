from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .models import Order

PAID, UNPAID = Order.PaymentStatus.PAID, Order.PaymentStatus.UNPAID


def day_numbers(restaurant, day):
    """
    What the system expects for one local day. Cash and UPI are counted on the day the money was
    received (paid_at); sales and unpaid orders on the day the order was placed. Cancelled orders are left out.
    shortcut: no opening cash float is kept, the owner sets the float aside before counting.
    """
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min), tz)
    live = Order.objects.filter(restaurant=restaurant).exclude(status=Order.Status.CANCELLED)

    placed = live.filter(created_at__gte=start, created_at__lt=end).aggregate(
        orders_count=Count("id"),
        sales=Sum("total"),
        unpaid_count=Count("id", filter=Q(payment_status=UNPAID)),
        unpaid_total=Sum("total", filter=Q(payment_status=UNPAID)),
    )
    received = live.filter(payment_status=PAID, paid_at__gte=start, paid_at__lt=end).aggregate(
        cash_expected=Sum("total", filter=Q(payment_method=Order.PaymentMethod.CASH)),
        upi_received=Sum("total", filter=Q(payment_method=Order.PaymentMethod.UPI)),
    )
    return {k: v or Decimal("0") for k, v in {**placed, **received}.items()}
