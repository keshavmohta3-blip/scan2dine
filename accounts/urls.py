from django.contrib.auth import views as auth_views
from django.urls import path

from .views import PasswordChangeView, ThrottledLoginView

app_name = "accounts"

urlpatterns = [
    path("login/", ThrottledLoginView.as_view(), name="login"),
    path("password/", PasswordChangeView.as_view(), name="password_change"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]

