from django.contrib import admin

from .models import DiningTable, QRCode, Restaurant, RestaurantUser, Subscription


class SubscriptionInline(admin.StackedInline):
    model = Subscription
    extra = 0


class RestaurantUserInline(admin.TabularInline):
    model = RestaurantUser
    extra = 0


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "city", "phone", "is_active", "created_at")
    list_filter = ("is_active", "city")
    search_fields = ("name", "slug", "phone", "email")
    inlines = [SubscriptionInline, RestaurantUserInline]


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "plan", "status", "monthly_price", "start_date", "end_date")
    list_filter = ("plan", "status")
    search_fields = ("restaurant__name",)


@admin.register(RestaurantUser)
class RestaurantUserAdmin(admin.ModelAdmin):
    list_display = ("user", "restaurant", "role")
    list_filter = ("role",)
    search_fields = ("user__email", "restaurant__name")


@admin.register(DiningTable)
class DiningTableAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "number", "label", "is_active")
    list_filter = ("is_active",)
    search_fields = ("restaurant__name", "label")


@admin.register(QRCode)
class QRCodeAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "kind", "table", "created_at")
    list_filter = ("kind",)
    search_fields = ("restaurant__name",)
