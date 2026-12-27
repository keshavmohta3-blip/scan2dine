import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from restaurants.models import Subscription
from superadmin.models import OnlinePayment, SubscriptionPayment
from superadmin.views import _extend, _locked_subscription  # the same "add days" rule the super admin uses

ORDERS_URL = "https://api.razorpay.com/v1/orders"


class RazorpayError(Exception):
    pass


def configured():
    return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def price_for(subscription):
    own = subscription.monthly_price if subscription else Decimal("0")
    return own if own > 0 else Decimal(str(settings.PLAN_PRICE_INR))


def create_order(amount, receipt):
    """Ask Razorpay for an order worth `amount` rupees. Returns its id."""
    body = json.dumps({"amount": int((amount * 100).to_integral_value()), "currency": "INR", "receipt": receipt}).encode()
    token = base64.b64encode(f"{settings.RAZORPAY_KEY_ID}:{settings.RAZORPAY_KEY_SECRET}".encode()).decode()
    request = urllib.request.Request(ORDERS_URL, body, {"Content-Type": "application/json", "Authorization": "Basic " + token})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            order_id = json.load(response).get("id")
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise RazorpayError("Razorpay did not answer") from error
    if not order_id:
        raise RazorpayError("Razorpay sent no order id")
    return order_id



def _sign(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _same(expected, given):
    return hmac.compare_digest(expected.encode(), given.encode())  # bytes: odd characters cannot raise


def valid_payment_signature(order_id, payment_id, signature):
    secret = settings.RAZORPAY_KEY_SECRET
    return bool(secret) and _same(_sign(secret, f"{order_id}|{payment_id}".encode()), signature)


def valid_webhook_signature(body, signature):
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    return bool(secret) and _same(_sign(secret, body), signature)


def fulfil(order_id, payment_id, paid_paise=None):
    """Turn a paid order into days of service. Safe to call twice: the second call changes nothing.
    Returns the OnlinePayment, or None if the order is unknown or the amount does not match."""
    with transaction.atomic():
        payment = OnlinePayment.objects.select_for_update().filter(razorpay_order_id=order_id).first()
        if payment is None:
            return None
        if payment.status == OnlinePayment.Status.PAID:
            return payment
        if paid_paise is not None and paid_paise != int((payment.amount * 100).to_integral_value()):
            return None
        sub = _locked_subscription(payment.restaurant)
        sub.end_date = _extend(sub, payment.days)
        sub.plan, sub.status = Subscription.Plan.MONTHLY, Subscription.Status.ACTIVE
        sub.save(update_fields=["end_date", "plan", "status"])
        SubscriptionPayment.objects.create(
            restaurant=payment.restaurant, amount=payment.amount, days_added=payment.days, note=f"Razorpay {payment_id}"[:200],
        )
        payment.status, payment.razorpay_payment_id, payment.paid_at = OnlinePayment.Status.PAID, payment_id[:40], timezone.now()
        payment.save(update_fields=["status", "razorpay_payment_id", "paid_at"])
        return payment
