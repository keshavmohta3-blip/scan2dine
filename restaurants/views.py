from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render

from .decorators import restaurant_required
from .forms import RestaurantRegistrationForm
from .stats import dashboard_stats
from .trend import trend


def register(request):
    if request.user.is_authenticated:
        return redirect("restaurants:dashboard")

    form = RestaurantRegistrationForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome to Scan2Dine! Your {settings.TRIAL_DAYS}-day free trial has started.")
        return redirect("restaurants:dashboard")
    return render(request, "restaurants/register.html", {"form": form, "trial_days": settings.TRIAL_DAYS})


@restaurant_required
def dashboard(request):
    # Only request.restaurant is used here, never an id from the browser.
    role = request.membership.get_role_display()
    return render(
        request,
        "restaurants/dashboard.html",
        {
            "restaurant": request.restaurant,
            "subscription": request.restaurant.subscription,
            "role": role,
            "stats": dashboard_stats(request.restaurant),
            "trend": trend(request.restaurant) if role == "Owner" else None,  # sales figures are owner-only
        },
    )
