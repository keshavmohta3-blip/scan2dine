from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .decorators import restaurant_owner_required
from .models import RestaurantUser
from .staff_forms import StaffForm


def _staff(restaurant):
    return RestaurantUser.objects.filter(
        restaurant=restaurant, role=RestaurantUser.Role.STAFF
    ).select_related("user").order_by("user__first_name")


@restaurant_owner_required
def staff_list(request):
    form = StaffForm(request.POST or None, restaurant=request.restaurant)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.save()
        except IntegrityError:  # double click: the same email was saved a moment ago
            form.add_error("email", "An account with this email already exists.")
        else:
            messages.success(request, f"{user.first_name} can now log in with {user.email}.")
            return redirect("restaurants:staff")
    return render(
        request,
        "restaurants/staff.html",
        {"restaurant": request.restaurant, "staff": _staff(request.restaurant), "form": form},
    )


@restaurant_owner_required
@require_POST
def staff_remove(request, pk):
    # only STAFF of this owner's restaurant can be found, so the owner can never remove
    # themselves or anybody from another restaurant
    member = get_object_or_404(_staff(request.restaurant), pk=pk)
    name = member.user.first_name or member.user.email
    member.user.delete()  # also removes the membership
    messages.success(request, f"{name} was removed and can no longer log in.")
    return redirect("restaurants:staff")
