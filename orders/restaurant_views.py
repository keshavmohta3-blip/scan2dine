from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from restaurants.decorators import restaurant_owner_required, restaurant_required
from restaurants.models import DiningTable

from .forms import PaymentSettingsForm
from menu.models import MenuCategory

from .models import Order, OrderItem, PaymentSettings

ACTIVE = [Order.Status.NEW, Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY]
KITCHEN = [Order.Status.NEW, Order.Status.ACCEPTED, Order.Status.PREPARING]
BACK = {"orders": "orders:list", "kitchen": "orders:kitchen"}


def _orders(restaurant, statuses):
    # Always limited to the one restaurant of the logged-in user.
    return (
        Order.objects.filter(restaurant=restaurant, status__in=statuses)
        .prefetch_related("items")
    )


@restaurant_required
def order_list(request):
    active = _orders(request.restaurant, ACTIVE).order_by("created_at")
    # shortcut: only the last 20 finished orders are shown, a full history page comes later
    finished = (
        Order.objects.filter(
            restaurant=request.restaurant,
            status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED],
        )
        .prefetch_related("items")
        .order_by("-updated_at")[:20]
    )
    return render(
        request,
        "orders/list.html",
        {
            "active": active,
            "finished": finished,
            "back": "orders",
            "now": timezone.localtime(),
            "new_count": sum(o.status == Order.Status.NEW for o in active),
        },
    )


@restaurant_required
def kitchen(request):
    orders = _orders(request.restaurant, KITCHEN).order_by("created_at")  # oldest first
    stations = sorted(
        set(MenuCategory.objects.filter(restaurant=request.restaurant).exclude(station="").values_list("station", flat=True))
    )
    # ?station=Tandoor shows only that station's dishes; "~" means dishes with no station. Unknown names show everything.
    chosen = request.GET.get("station", "")
    if stations and (chosen in stations or chosen == "~"):
        value = "" if chosen == "~" else chosen
        orders = (
            Order.objects.filter(restaurant=request.restaurant, status__in=KITCHEN, items__station=value)
            .distinct()
            .prefetch_related(Prefetch("items", queryset=OrderItem.objects.filter(station=value)))
            .order_by("created_at")
        )
    else:
        chosen = ""
    return render(
        request,
        "orders/kitchen.html",
        {
            "orders": orders,
            "stations": stations,
            "station_filter": chosen,
            "back": "kitchen",
            "now": timezone.localtime(),
            "new_count": sum(o.status == Order.Status.NEW for o in orders),
        },
    )


@restaurant_required
@require_POST
def order_set_status(request, pk):
    order = get_object_or_404(Order, pk=pk, restaurant=request.restaurant)
    target = request.POST.get("to", "")
    back = BACK.get(request.POST.get("back"), "orders:list")

    allowed = target == order.next_status or (target == Order.Status.CANCELLED and order.can_cancel)
    if not allowed:
        messages.error(request, f"Order #{order.order_number} is already {order.get_status_display()}.")
        return redirect(back)

    # Changes the row only if nobody else changed it a moment ago (two staff clicking together).
    changed = Order.objects.filter(pk=order.pk, restaurant=request.restaurant, status=order.status).update(
        status=target, updated_at=timezone.now()
    )
    if changed:
        if target == Order.Status.COMPLETED and order.table_id:
            DiningTable.objects.filter(pk=order.table_id, restaurant=request.restaurant).update(needs_cleaning=True)
        label = dict(Order.Status.choices)[target]
        messages.success(request, f"Order #{order.order_number} is now {label}.")
    else:
        messages.error(request, f"Order #{order.order_number} was just changed by someone else.")
    return redirect(back)


@restaurant_required
@require_POST
def order_mark_paid(request, pk):
    order = get_object_or_404(Order, pk=pk, restaurant=request.restaurant)
    back = BACK.get(request.POST.get("back"), "orders:list")
    if order.status == Order.Status.CANCELLED:
        messages.error(request, f"Order #{order.order_number} is cancelled, so it cannot be marked paid.")
        return redirect(back)
    # only an unpaid order changes, so a double click does nothing the second time
    changed = Order.objects.filter(
        pk=order.pk, restaurant=request.restaurant, payment_status=Order.PaymentStatus.UNPAID
    ).update(payment_status=Order.PaymentStatus.PAID, paid_at=timezone.now(), updated_at=timezone.now())
    if changed:
        messages.success(request, f"Order #{order.order_number} is marked as paid.")
    return redirect(back)


@restaurant_owner_required
def payment_settings(request):
    settings_row = PaymentSettings.objects.filter(restaurant=request.restaurant).first()
    form = PaymentSettingsForm(request.POST or None, instance=settings_row)
    if request.method == "POST" and form.is_valid():
        row = form.save(commit=False)
        row.restaurant = request.restaurant  # never taken from the browser
        row.save()
        messages.success(request, "Payment settings saved.")
        return redirect("orders:payment_settings")
    return render(request, "orders/payment_settings.html", {"form": form})
