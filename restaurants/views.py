from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render

from .decorators import restaurant_required
from .forms import RestaurantRegistrationForm
from .stats import dashboard_stats


def register(request):
    if request.user.is_authenticated:
        return redirect("restaurants:dashboard")

    form = RestaurantRegistrationForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to Scan2Dine! Your 14-day free trial has started.")
        return redirect("restaurants:dashboard")
    return render(request, "restaurants/register.html", {"form": form})


@restaurant_required
def dashboard(request):
    # Only request.restaurant is used here, never an id from the browser.
    return render(
        request,
        "restaurants/dashboard.html",
        {
            "restaurant": request.restaurant,
            "subscription": request.restaurant.subscription,
            "role": request.membership.get_role_display(),
            "stats": dashboard_stats(request.restaurant),
        },
    )
