from django.shortcuts import get_object_or_404, render

from restaurants.decorators import restaurant_required

from .models import Order


@restaurant_required
def kot(request, pk):
    """Kitchen order ticket: what to cook, no prices, grouped by station. ?station=Name prints one station only."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items").exclude(status=Order.Status.CANCELLED),
        pk=pk, restaurant=request.restaurant,
    )
    only = request.GET.get("station")
    groups = {}
    for item in order.items.all():
        if only is None or item.station == (only if only != "~" else ""):
            groups.setdefault(item.station or "Main kitchen", []).append(item)
    return render(request, "orders/kot.html", {"order": order, "restaurant": request.restaurant, "groups": groups})
