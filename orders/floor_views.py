from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from restaurants.decorators import restaurant_required
from restaurants.models import DiningTable

from .models import Order
from .restaurant_views import ACTIVE

# shortcut: unpaid money is looked for in the last 12 hours only, a sitting is never longer than that
SITTING_HOURS = 12


@restaurant_required
def floor(request):
    restaurant = request.restaurant
    tables = list(DiningTable.objects.filter(restaurant=restaurant, is_active=True))
    orders = (
        Order.objects.filter(
            restaurant=restaurant, table__in=tables,
            created_at__gte=timezone.now() - timedelta(hours=SITTING_HOURS),
        )
        .exclude(status=Order.Status.CANCELLED)
    )
    by_table = defaultdict(list)
    for order in orders:
        by_table[order.table_id].append(order)

    cards, counts = [], {"busy": 0, "cleaning": 0, "free": 0}
    for table in tables:
        mine = by_table[table.id]
        busy = [o for o in mine if o.status in ACTIVE]
        state = "busy" if busy else "cleaning" if table.needs_cleaning else "free"
        counts[state] += 1
        cards.append({
            "table": table, "state": state, "orders": len(busy),
            "waiting": max((o.minutes_waiting for o in busy), default=0),
            "late": any(o.is_late for o in busy),
            "due": sum((o.total for o in mine if not o.is_paid), Decimal("0")),
        })
    return render(request, "orders/floor.html", {"cards": cards, "counts": counts})


@restaurant_required
@require_POST
def floor_clean(request, pk):
    # only this restaurant's own table
    table = get_object_or_404(DiningTable, pk=pk, restaurant=request.restaurant)
    DiningTable.objects.filter(pk=table.pk).update(needs_cleaning=False)
    messages.success(request, f"Table {table.number} is ready for the next guests.")
    return redirect("orders:floor")
