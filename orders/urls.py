from django.urls import path

from . import customer_views

from . import bill_views, day_views, floor_views, inventory_views, kot_views, report_views, reservation_views, restaurant_views, team_views, views

app_name = "orders"

urlpatterns = [
    path("restaurant/<slug:slug>/order/", views.order_place, name="place"),
    path("order/<uuid:token>/", views.order_status, name="status"),
    # Restaurant side (owner and staff)
    path("dashboard/orders/", restaurant_views.order_list, name="list"),
    path("dashboard/kitchen/", restaurant_views.kitchen, name="kitchen"),
    path("dashboard/orders/<int:pk>/paid/", restaurant_views.order_mark_paid, name="mark_paid"),
    path("dashboard/orders/<int:pk>/bill/", bill_views.bill, name="bill"),
    path("dashboard/orders/<int:pk>/kot/", kot_views.kot, name="kot"),
    path("dashboard/reservations/", reservation_views.reservations, name="reservations"),
    path("dashboard/reservations/<int:pk>/status/", reservation_views.reservation_status, name="reservation_status"),
    path("dashboard/floor/", floor_views.floor, name="floor"),
    path("dashboard/floor/<int:pk>/clean/", floor_views.floor_clean, name="floor_clean"),
    path("dashboard/close-day/", day_views.day_close, name="day_close"),
    path("dashboard/customers/", customer_views.customers, name="customers"),
    path("dashboard/customers/<str:phone>/", customer_views.customer_detail, name="customer"),
    path("dashboard/inventory/", inventory_views.inventory, name="inventory"),
    path("dashboard/inventory/<int:pk>/", inventory_views.inventory_item, name="inventory_item"),
    path("dashboard/team/", team_views.team, name="team"),
    path("dashboard/team/attendance/", team_views.attendance, name="attendance"),
    path("dashboard/team/<int:pk>/", team_views.employee, name="employee"),
    path("dashboard/reports/", report_views.report, name="report"),
    path("dashboard/payments/", restaurant_views.payment_settings, name="payment_settings"),
    path("dashboard/orders/<int:pk>/status/", restaurant_views.order_set_status, name="set_status"),
]
