from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .models import RestaurantUser


def _denied(request, reason):
    return render(request, "restaurants/access_denied.html", {"reason": reason}, status=403)


def block_reason(restaurant):
    """Returns None if the restaurant may use the platform, else why not."""
    if not restaurant.is_active:
        return "inactive"
    subscription = getattr(restaurant, "subscription", None)
    if subscription is None or not subscription.is_valid:
        return "expired"
    return None


def restaurant_required(view):
    """
    Put this on EVERY restaurant-side page. It:
      1. makes sure the user is logged in,
      2. finds the ONE restaurant this user belongs to,
      3. blocks switched-off restaurants and expired subscriptions,
      4. stores the restaurant in request.restaurant.

    Rule: views must read and write data ONLY through request.restaurant,
    never through an id sent by the browser. That is what keeps restaurants apart.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        membership = (
            RestaurantUser.objects.select_related("restaurant")
            .filter(user=request.user)
            .first()
        )
        if membership is None:
            if request.user.is_superuser:  # you belong to no restaurant, your home is the platform page
                return redirect("superadmin:overview")
            return _denied(request, "no_restaurant")

        reason = block_reason(membership.restaurant)
        if reason:
            return _denied(request, reason)

        request.restaurant = membership.restaurant
        request.membership = membership
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def restaurant_owner_required(view):
    """Same as restaurant_required, but only the restaurant OWNER may enter."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.membership.role != RestaurantUser.Role.OWNER:
            return _denied(request, "owner_only")
        return view(request, *args, **kwargs)

    return restaurant_required(wrapper)


def owner_billing_required(view):
    """Owner-only page that must still open after the subscription ended, or nobody could ever renew."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        membership = RestaurantUser.objects.select_related("restaurant").filter(user=request.user).first()
        if membership is None:
            return _denied(request, "no_restaurant")
        if not membership.restaurant.is_active:
            return _denied(request, "inactive")
        if membership.role != RestaurantUser.Role.OWNER:
            return _denied(request, "owner_only")
        request.restaurant, request.membership = membership.restaurant, membership
        return view(request, *args, **kwargs)

    return login_required(wrapper)
