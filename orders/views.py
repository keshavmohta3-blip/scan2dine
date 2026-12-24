import json
import time

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from restaurants.decorators import block_reason
from restaurants.models import Restaurant

from .models import Order
from .payments import upi_id_for, upi_link
from .services import OrderError, place_order

# shortcut: counted per browser session, so clearing cookies resets it; use per-IP limits before going live
MAX_ORDERS = 5
WINDOW_SECONDS = 600


@require_POST
def order_place(request, slug):
    restaurant = get_object_or_404(Restaurant, slug=slug)
    if block_reason(restaurant):
        return JsonResponse({"error": "Online ordering is not available right now."}, status=503)

    now = time.time()
    recent = [t for t in request.session.get("order_times", []) if now - t < WINDOW_SECONDS]
    if len(recent) >= MAX_ORDERS:
        return JsonResponse({"error": "Too many orders. Please wait a few minutes."}, status=429)

    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Something went wrong. Please try again."}, status=400)

    try:
        order = place_order(restaurant, request.session.get("order_context"), payload)
    except OrderError as error:
        return JsonResponse({"error": error.message, "remove": error.remove}, status=400)

    request.session["order_times"] = recent + [now]
    return JsonResponse({"url": reverse("orders:status", args=[order.token])})


def order_status(request, token):
    """The customer's own page. The long random token in the link is the only key."""
    order = get_object_or_404(Order.objects.select_related("restaurant"), token=token)
    steps = [Order.Status.NEW, Order.Status.ACCEPTED, Order.Status.PREPARING,
             Order.Status.READY, Order.Status.COMPLETED]
    finished = order.status in (Order.Status.COMPLETED, Order.Status.CANCELLED)
    upi_id = upi_id_for(order.restaurant)
    # The pay link is shown only while an UPI order is still unpaid and alive.
    show_upi = (
        order.payment_method == Order.PaymentMethod.UPI
        and not order.is_paid
        and order.status != Order.Status.CANCELLED
        and bool(upi_id)
    )
    return render(
        request,
        "orders/status.html",
        {
            "show_upi": show_upi,
            "upi_id": upi_id,
            "upi_link": upi_link(order, upi_id) if show_upi else "",
            "order": order,
            "items": order.items.all(),
            "steps": [(s.label, s == order.status) for s in steps],
            "refresh": not finished,
        },
    )
