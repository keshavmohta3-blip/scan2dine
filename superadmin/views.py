from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from menu.models import MenuItem
from orders.models import Order
from restaurants.models import DiningTable, Restaurant, RestaurantUser, Subscription

from .decorators import superuser_required
from .forms import FreeDaysForm, PaymentForm
from .models import SubscriptionPayment

SOON_DAYS = 3  # "ending soon" means this many days or fewer


def _valid(today):
    """A subscription that lets the restaurant work today."""
    return Q(
        subscription__status__in=[Subscription.Status.TRIAL, Subscription.Status.ACTIVE],
        subscription__end_date__gte=today,
    )


def state_of(restaurant):
    """One word for the list: suspended, trial, active, expired."""
    sub = getattr(restaurant, "subscription", None)
    if not restaurant.is_active:
        return "suspended"
    if sub is None or not sub.is_valid:
        return "expired"
    return sub.status


@superuser_required
def overview(request):
    today = timezone.localdate()
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    counts = Restaurant.objects.aggregate(
        total=Count("id"),
        suspended=Count("id", filter=Q(is_active=False)),
        trials=Count("id", filter=Q(is_active=True) & _valid(today) & Q(subscription__status="trial")),
        paying=Count("id", filter=Q(is_active=True) & _valid(today) & Q(subscription__status="active")),
        new_week=Count("id", filter=Q(created_at__gte=timezone.now() - timedelta(days=7))),
    )
    counts["expired"] = counts["total"] - counts["suspended"] - counts["trials"] - counts["paying"]

    orders = Order.objects.filter(created_at__gte=midnight).exclude(status=Order.Status.CANCELLED).aggregate(
        count=Count("id"), sales=Sum("total")
    )
    month_start = today.replace(day=1)
    money = SubscriptionPayment.objects.aggregate(
        month=Sum("amount", filter=Q(paid_on__gte=month_start)), total=Sum("amount")
    )
    soon = (
        Restaurant.objects.filter(is_active=True).filter(
            _valid(today), subscription__end_date__lte=today + timedelta(days=SOON_DAYS)
        )
        .select_related("subscription")
        .order_by("subscription__end_date")[:10]
    )
    return render(
        request,
        "superadmin/overview.html",
        {
            "counts": counts,
            "orders_today": orders["count"],
            "sales_today": orders["sales"] or Decimal("0"),
            "revenue_month": money["month"] or Decimal("0"),
            "revenue_total": money["total"] or Decimal("0"),
            "soon": soon,
            "soon_days": SOON_DAYS,
        },
    )


@superuser_required
def restaurant_list(request):
    today = timezone.localdate()
    query = request.GET.get("q", "").strip()
    state = request.GET.get("state", "")

    rows = (
        Restaurant.objects.select_related("subscription")
        .prefetch_related(
            Prefetch(
                "members",
                queryset=RestaurantUser.objects.filter(role="owner").select_related("user"),
                to_attr="owners",
            )
        )
        .annotate(order_count=Count("orders_order_set"), last_order=Max("orders_order_set__created_at"))
        .order_by("-created_at")
    )
    if query:
        rows = rows.filter(
            Q(name__icontains=query) | Q(phone__icontains=query) | Q(city__icontains=query)
            | Q(members__user__email__icontains=query)
        ).distinct()
    if state == "suspended":
        rows = rows.filter(is_active=False)
    elif state in ("trial", "active"):
        rows = rows.filter(_valid(today), is_active=True, subscription__status=state)
    elif state == "expired":
        rows = rows.filter(is_active=True).exclude(_valid(today))
    elif state == "soon":
        rows = rows.filter(
            _valid(today), is_active=True, subscription__end_date__lte=today + timedelta(days=SOON_DAYS)
        )

    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    for restaurant in page:
        restaurant.state = state_of(restaurant)
    return render(request, "superadmin/restaurants.html", {"page": page, "q": query, "state": state})


@superuser_required
def restaurant_detail(request, pk):
    restaurant = get_object_or_404(Restaurant.objects.select_related("subscription"), pk=pk)
    owners = RestaurantUser.objects.filter(restaurant=restaurant).select_related("user").order_by("role")
    stats = Order.objects.filter(restaurant=restaurant).aggregate(
        orders=Count("id"), last=Max("created_at"), sales=Sum("total", filter=~Q(status="cancelled"))
    )
    return render(
        request,
        "superadmin/detail.html",
        {
            "restaurant": restaurant,
            "state": state_of(restaurant),
            "members": owners,
            "stats": stats,
            "dishes": MenuItem.objects.filter(restaurant=restaurant).count(),
            "tables": DiningTable.objects.filter(restaurant=restaurant).count(),
            "payments": SubscriptionPayment.objects.filter(restaurant=restaurant)[:20],
            "payment_form": PaymentForm(),
            "days_form": FreeDaysForm(),
        },
    )


def _extend(subscription, days):
    """New end date: from today if the plan already ended, otherwise from the current end date."""
    start = max(subscription.end_date, timezone.localdate())
    return start + timedelta(days=days)


def _locked_subscription(restaurant):
    sub = Subscription.objects.select_for_update().filter(restaurant=restaurant).first()
    return sub or Subscription.start_trial(restaurant, days=0)


@superuser_required
@require_POST
def record_payment(request, pk):
    restaurant = get_object_or_404(Restaurant, pk=pk)
    form = PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Payment not saved: " + "; ".join(e for errs in form.errors.values() for e in errs))
        return redirect("superadmin:detail", pk=pk)
    data = form.cleaned_data
    with transaction.atomic():
        sub = _locked_subscription(restaurant)
        sub.end_date = _extend(sub, data["days"])
        sub.plan, sub.status = Subscription.Plan.MONTHLY, Subscription.Status.ACTIVE
        sub.save(update_fields=["end_date", "plan", "status"])
        SubscriptionPayment.objects.create(
            restaurant=restaurant, amount=data["amount"], days_added=data["days"],
            note=data["note"], recorded_by=request.user,
        )
    messages.success(request, f"Saved. {restaurant.name} is active until {sub.end_date:%d %b %Y}.")
    return redirect("superadmin:detail", pk=pk)


@superuser_required
@require_POST
def free_days(request, pk):
    restaurant = get_object_or_404(Restaurant, pk=pk)
    form = FreeDaysForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter 1 to 90 free days.")
        return redirect("superadmin:detail", pk=pk)
    with transaction.atomic():
        sub = _locked_subscription(restaurant)
        sub.end_date = _extend(sub, form.cleaned_data["days"])
        if sub.status in (Subscription.Status.EXPIRED, Subscription.Status.CANCELLED):
            sub.status = (
                Subscription.Status.ACTIVE if sub.plan == Subscription.Plan.MONTHLY else Subscription.Status.TRIAL
            )
        sub.save(update_fields=["end_date", "status"])
    messages.success(request, f"Added free days. {restaurant.name} now runs until {sub.end_date:%d %b %Y}.")
    return redirect("superadmin:detail", pk=pk)


@superuser_required
@require_POST
def toggle_active(request, pk):
    restaurant = get_object_or_404(Restaurant, pk=pk)
    restaurant.is_active = not restaurant.is_active
    restaurant.save(update_fields=["is_active"])
    messages.success(
        request, f"{restaurant.name} is now {'active' if restaurant.is_active else 'suspended'}."
    )
    return redirect("superadmin:detail", pk=pk)
