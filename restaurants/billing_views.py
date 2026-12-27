import json
import time
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from superadmin.models import OnlinePayment, SubscriptionPayment

from .billing import (
    RazorpayError, configured, create_order, fulfil, price_for, valid_payment_signature, valid_webhook_signature,
)
from .decorators import owner_billing_required

REUSE_MINUTES = 30
SHOW_MINUTES = 60


@owner_billing_required
def billing(request):
    restaurant = request.restaurant
    sub = getattr(restaurant, "subscription", None)
    pay = None
    order = request.GET.get("order", "")
    if order.isdigit():
        pay = OnlinePayment.objects.filter(
            pk=order, restaurant=restaurant, status=OnlinePayment.Status.CREATED,
            created_at__gte=timezone.now() - timedelta(minutes=SHOW_MINUTES),
        ).first()
    checkout = None
    if pay and configured():
        checkout = {
            "key": settings.RAZORPAY_KEY_ID, "amount": int((pay.amount * 100).to_integral_value()), "currency": "INR",
            "order_id": pay.razorpay_order_id, "name": "Scan2Dine", "description": f"{pay.days} days for {restaurant.name}",
            "email": request.user.email,
        }
    return render(request, "restaurants/billing.html", {
        "sub": sub, "price": price_for(sub), "days": settings.PLAN_DAYS, "configured": configured(),
        "test_mode": settings.RAZORPAY_KEY_ID.startswith("rzp_test_"), "checkout": checkout,
        "history": SubscriptionPayment.objects.filter(restaurant=restaurant)[:10],
    })



@owner_billing_required
@require_POST
def billing_start(request):
    restaurant = request.restaurant
    back = reverse("restaurants:billing")
    if not configured():
        messages.error(request, "Online payment is not set up yet. Please contact Scan2Dine support.")
        return redirect(back)
    amount, days = price_for(getattr(restaurant, "subscription", None)), settings.PLAN_DAYS
    # a second click must not open a second order: reuse the one made a moment ago
    pay = OnlinePayment.objects.filter(
        restaurant=restaurant, status=OnlinePayment.Status.CREATED, amount=amount, days=days,
        created_at__gte=timezone.now() - timedelta(minutes=REUSE_MINUTES),
    ).first()
    if pay is None:
        try:
            order_id = create_order(amount, f"s2d-{restaurant.pk}-{int(time.time())}")
        except RazorpayError:
            messages.error(request, "Could not start the payment. Please try again in a minute.")
            return redirect(back)
        pay = OnlinePayment.objects.create(restaurant=restaurant, razorpay_order_id=order_id, amount=amount, days=days)
    return redirect(f"{back}?order={pay.pk}")


@owner_billing_required
@require_POST
def billing_verify(request):
    order_id = request.POST.get("razorpay_order_id", "")
    payment_id = request.POST.get("razorpay_payment_id", "")
    signature = request.POST.get("razorpay_signature", "")
    mine = OnlinePayment.objects.filter(restaurant=request.restaurant, razorpay_order_id=order_id).exists()
    if mine and valid_payment_signature(order_id, payment_id, signature) and fulfil(order_id, payment_id):
        sub = request.restaurant.subscription
        sub.refresh_from_db()
        messages.success(request, f"Payment received. Your plan runs until {sub.end_date:%d %b %Y}.")
    else:
        messages.error(request, "We could not confirm that payment. If money was cut, please contact support with your payment id.")
    return redirect("restaurants:billing")


@csrf_exempt  # Razorpay cannot send our CSRF token; the signature below is the proof that the call is real
@require_POST
def billing_webhook(request):
    """Razorpay tells us about a payment even if the owner closed the browser before coming back."""
    if not valid_webhook_signature(request.body, request.headers.get("X-Razorpay-Signature", "")):
        return HttpResponse(status=400)
    try:
        data = json.loads(request.body)
        entity = data["payload"]["payment"]["entity"]
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=200)  # a call we do not understand is not worth a retry
    if data.get("event") in ("payment.captured", "order.paid") and entity.get("status") == "captured" and entity.get("currency") == "INR":
        fulfil(str(entity.get("order_id", "")), str(entity.get("id", "")), entity.get("amount"))
    return HttpResponse(status=200)
