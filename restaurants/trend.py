from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from orders.models import Order


def _midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def _window(live, lo, hi):
    r = live.filter(created_at__gte=lo, created_at__lte=hi).aggregate(orders=Count("id"), sales=Sum("total"))
    return r["orders"], r["sales"] or Decimal("0")


def _pct(now, before):
    return None if not before else round((now - before) * 100 / before)


def _label(hour):
    return f"{hour % 12 or 12}{'a' if hour < 12 else 'p'}"


def trend(restaurant, now=None):
    """
    Orders per hour today, and today so far against the same weekday last week up to the same time.
    Cancelled orders are left out. shortcut: today's orders are bucketed in Python, fine for a few
    hundred a day; move to a database GROUP BY if one restaurant ever takes thousands a day.
    """
    now = timezone.localtime(now)
    today = now.date()
    live = Order.objects.filter(restaurant=restaurant).exclude(status=Order.Status.CANCELLED)

    counts = [0] * 24
    day = live.filter(created_at__gte=_midnight(today), created_at__lt=_midnight(today + timedelta(days=1)))
    for created in day.values_list("created_at", flat=True):
        counts[timezone.localtime(created).hour] += 1

    busy = [h for h, c in enumerate(counts) if c]
    lo, hi = min([8] + busy), max([22] + busy)
    top = max(counts)
    bars = [
        {"label": _label(h), "count": counts[h], "now": h == now.hour,
         "height": round(counts[h] * 100 / top) if top else 0}
        for h in range(lo, hi + 1)
    ]
    peak = max(busy, key=lambda h: counts[h]) if busy else None  # first hour wins a tie

    orders_now, sales_now = _window(live, _midnight(today), now)
    week_ago = now - timedelta(days=7)
    orders_before, sales_before = _window(live, _midnight(today - timedelta(days=7)), week_ago)
    return {
        "bars": bars,
        "peak": {"label": _label(peak), "count": counts[peak]} if peak is not None else None,
        "weekday": now.strftime("%A"),
        "orders_now": orders_now, "orders_before": orders_before, "orders_pct": _pct(orders_now, orders_before),
        "sales_now": sales_now, "sales_before": sales_before, "sales_pct": _pct(sales_now, sales_before),
    }
