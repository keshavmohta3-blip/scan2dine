from django.contrib import admin

from .models import OnlinePayment, SubscriptionPayment


@admin.register(SubscriptionPayment)
class SubscriptionPaymentAdmin(admin.ModelAdmin):
    list_display = ["restaurant", "amount", "days_added", "paid_on", "note"]
    search_fields = ["restaurant__name"]


@admin.register(OnlinePayment)
class OnlinePaymentAdmin(admin.ModelAdmin):
    list_display = ["restaurant", "amount", "days", "status", "razorpay_payment_id", "created_at"]
    list_filter = ["status"]
    search_fields = ["restaurant__name", "razorpay_order_id", "razorpay_payment_id"]
    readonly_fields = [f.name for f in OnlinePayment._meta.fields]  # money records are never edited by hand
