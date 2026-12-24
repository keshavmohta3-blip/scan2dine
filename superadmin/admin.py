from django.contrib import admin

from .models import SubscriptionPayment


@admin.register(SubscriptionPayment)
class SubscriptionPaymentAdmin(admin.ModelAdmin):
    list_display = ["restaurant", "amount", "days_added", "paid_on", "note"]
    search_fields = ["restaurant__name"]
