from django.urls import path

from . import billing_views, profile_views, public_views, staff_views, table_views, views

app_name = "restaurants"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("dashboard/", views.dashboard, name="dashboard"),
    # Restaurant side (owner only)
    path("dashboard/tables/", table_views.table_list, name="tables"),
    path("dashboard/tables/<int:pk>/edit/", table_views.table_edit, name="table_edit"),
    path("dashboard/tables/<int:pk>/delete/", table_views.table_delete, name="table_delete"),
    path("dashboard/tables/<int:pk>/qr/<slug:fmt>/", table_views.table_qr, name="table_qr"),
    path("dashboard/takeaway/qr/<slug:fmt>/", table_views.takeaway_qr, name="takeaway_qr"),
    path("dashboard/profile/", profile_views.profile, name="profile"),
    path("dashboard/billing/", billing_views.billing, name="billing"),
    path("dashboard/billing/start/", billing_views.billing_start, name="billing_start"),
    path("dashboard/billing/verify/", billing_views.billing_verify, name="billing_verify"),
    path("billing/webhook/", billing_views.billing_webhook, name="billing_webhook"),
    path("dashboard/staff/", staff_views.staff_list, name="staff"),
    path("dashboard/staff/<int:pk>/remove/", staff_views.staff_remove, name="staff_remove"),
    # Customer side (opened by scanning a QR code)
    path(
        "restaurant/<slug:slug>/table/<int:number>/",
        public_views.customer_table,
        name="customer_table",
    ),
    path(
        "restaurant/<slug:slug>/takeaway/",
        public_views.customer_takeaway,
        name="customer_takeaway",
    ),
]
