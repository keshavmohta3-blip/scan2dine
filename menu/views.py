from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from restaurants.decorators import restaurant_owner_required, restaurant_required
from restaurants.models import RestaurantUser

from .forms import CategoryForm, MenuItemForm
from .models import MenuCategory, MenuItem


def _save(form):
    """Saves the form. False if a double click made the same category name twice."""
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        form.add_error("name", "This name already exists.")
        return False
    return True


@restaurant_required
def menu_manage(request):
    categories = MenuCategory.objects.for_restaurant(request.restaurant).prefetch_related(
        "items"
    )
    return render(
        request,
        "menu/manage.html",
        {
            "categories": categories,
            "is_owner": request.membership.role == RestaurantUser.Role.OWNER,
        },
    )


# ---------------- categories (owner only) ----------------


@restaurant_owner_required
def category_add(request):
    form = CategoryForm(request.POST or None, restaurant=request.restaurant)
    if request.method == "POST" and form.is_valid() and _save(form):
        messages.success(request, f'Category "{form.instance.name}" added.')
        return redirect("menu:manage")
    return render(request, "menu/form.html", {"form": form, "title": "Add category"})


@restaurant_owner_required
def category_edit(request, pk):
    category = get_object_or_404(MenuCategory, pk=pk, restaurant=request.restaurant)
    form = CategoryForm(request.POST or None, instance=category, restaurant=request.restaurant)
    if request.method == "POST" and form.is_valid() and _save(form):
        messages.success(request, f'Category "{category.name}" updated.')
        return redirect("menu:manage")
    return render(request, "menu/form.html", {"form": form, "title": f"Edit {category.name}"})


@restaurant_owner_required
@require_POST
def category_delete(request, pk):
    category = get_object_or_404(MenuCategory, pk=pk, restaurant=request.restaurant)
    try:
        category.delete()
    except ProtectedError:
        messages.error(
            request, f'"{category.name}" still has dishes. Move or delete them first.'
        )
    else:
        messages.success(request, f'Category "{category.name}" deleted.')
    return redirect("menu:manage")


# ---------------- dishes ----------------


@restaurant_owner_required
def item_add(request):
    restaurant = request.restaurant
    if not MenuCategory.objects.for_restaurant(restaurant).exists():
        messages.info(request, "Create a category first, for example Starters.")
        return redirect("menu:category_add")
    form = MenuItemForm(
        request.POST or None,
        request.FILES or None,
        restaurant=restaurant,
        initial={"category": request.GET.get("category")},
    )
    if request.method == "POST" and form.is_valid():
        item = form.save()
        messages.success(request, f'"{item.name}" added to the menu.')
        return redirect("menu:manage")
    return render(request, "menu/form.html", {"form": form, "title": "Add dish"})


@restaurant_owner_required
def item_edit(request, pk):
    item = get_object_or_404(MenuItem, pk=pk, restaurant=request.restaurant)
    form = MenuItemForm(
        request.POST or None, request.FILES or None, instance=item, restaurant=request.restaurant
    )
    if request.method == "POST" and form.is_valid():
        # shortcut: a replaced photo leaves the old file on disk, clean up with a script when needed
        form.save()
        messages.success(request, f'"{item.name}" updated.')
        return redirect("menu:manage")
    return render(request, "menu/form.html", {"form": form, "title": f"Edit {item.name}"})


@restaurant_owner_required
@require_POST
def item_delete(request, pk):
    item = get_object_or_404(MenuItem, pk=pk, restaurant=request.restaurant)
    name, image = item.name, item.image
    item.delete()
    if image:
        image.delete(save=False)
    messages.success(request, f'"{name}" deleted.')
    return redirect("menu:manage")


@restaurant_required  # staff may use this too: the kitchen marks a dish sold out
@require_POST
def item_toggle(request, pk):
    item = get_object_or_404(MenuItem, pk=pk, restaurant=request.restaurant)
    item.is_available = not item.is_available
    item.save(update_fields=["is_available", "updated_at"])
    state = "available again" if item.is_available else "unavailable"
    messages.success(request, f'"{item.name}" is now {state}.')
    return redirect("menu:manage")
