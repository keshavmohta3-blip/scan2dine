from django.contrib import admin

from .models import Order, OrderItem, PaymentSettings


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ["menu_item", "name", "food_type", "price", "quantity"]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["order_number", "restaurant", "mode", "table_number", "status", "payment_method", "payment_status", "total", "created_at"]
    list_filter = ["status", "payment_status", "payment_method", "mode", "restaurant"]
    inlines = [OrderItemInline]


@admin.register(PaymentSettings)
class PaymentSettingsAdmin(admin.ModelAdmin):
    list_display = ["restaurant", "upi_id"]
