from django.urls import path

from . import views

app_name = "superadmin"

urlpatterns = [
    path("platform/", views.overview, name="overview"),
    path("platform/restaurants/", views.restaurant_list, name="restaurants"),
    path("platform/restaurants/<int:pk>/", views.restaurant_detail, name="detail"),
    path("platform/restaurants/<int:pk>/payment/", views.record_payment, name="payment"),
    path("platform/restaurants/<int:pk>/free-days/", views.free_days, name="free_days"),
    path("platform/restaurants/<int:pk>/toggle/", views.toggle_active, name="toggle"),
]
