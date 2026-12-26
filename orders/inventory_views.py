from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render

from restaurants.decorators import restaurant_owner_required
from restaurants.models import Restaurant

from .models import InventoryItem, StockEntry

ZERO = Decimal("0")
QTY = {"max_digits": 10, "decimal_places": 3, "min_value": ZERO, "max_value": Decimal("1000000")}


def _num(placeholder="0"):
    return forms.NumberInput(attrs={"class": "form-control", "step": "any", "inputmode": "decimal", "placeholder": placeholder})


class ItemForm(forms.Form):
    name = forms.CharField(max_length=60, widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Paneer"}))
    unit = forms.ChoiceField(choices=InventoryItem.Unit.choices, widget=forms.Select(attrs={"class": "form-select"}))
    opening = forms.DecimalField(required=False, label="Stock now", widget=_num(), **QTY)
    low_level = forms.DecimalField(required=False, label="Warn me at", widget=_num(), **QTY)

    def __init__(self, restaurant, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if InventoryItem.objects.filter(restaurant=self.restaurant, name__iexact=name).exists():
            raise forms.ValidationError("You already track this item.")
        return name


class MoveForm(forms.Form):
    reason = forms.ChoiceField(
        choices=[c for c in StockEntry.Reason.choices if c[0] != "opening"],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quantity = forms.DecimalField(widget=_num(), **QTY)
    note = forms.CharField(required=False, max_length=100, widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional"}))

    def clean(self):
        data = super().clean()
        if data.get("quantity") == ZERO and data.get("reason") != "recount":
            self.add_error("quantity", "Enter more than 0.")
        return data


def stock_of(item):
    return StockEntry.objects.filter(item=item).aggregate(s=Sum("change"))["s"] or ZERO



@restaurant_owner_required
def inventory(request):
    restaurant = request.restaurant
    form = ItemForm(restaurant, request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                item = InventoryItem.objects.create(
                    restaurant=restaurant, name=d["name"], unit=d["unit"], low_level=d["low_level"] or ZERO,
                )
                if d["opening"]:
                    StockEntry.objects.create(
                        restaurant=restaurant, item=item, change=d["opening"],
                        reason=StockEntry.Reason.OPENING, created_by=request.user,
                    )
        except IntegrityError:  # two people added the same name at the same moment
            form.add_error("name", "You already track this item.")
        else:
            messages.success(request, f"Added {item.name}.")
            return redirect("orders:inventory")
    items = InventoryItem.objects.filter(restaurant=restaurant).annotate(
        stock=Coalesce(Sum("entries__change"), Value(ZERO), output_field=DecimalField(max_digits=14, decimal_places=3))
    )
    rows = [{"item": i, "stock": i.stock, "low": i.low_level > 0 and i.stock <= i.low_level} for i in items]
    rows.sort(key=lambda r: (not r["low"], r["item"].name.lower()))
    return render(request, "orders/inventory.html", {"rows": rows, "form": form, "low_count": sum(r["low"] for r in rows)})



@restaurant_owner_required
def inventory_item(request, pk):
    restaurant = request.restaurant
    item = get_object_or_404(InventoryItem, pk=pk, restaurant=restaurant)
    form = MoveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reason, qty = form.cleaned_data["reason"], form.cleaned_data["quantity"]
        with transaction.atomic():
            # lock, then read the stock again: two people using the same item at once cannot take it below zero
            Restaurant.objects.select_for_update().get(pk=restaurant.pk)
            stock = stock_of(item)
            change = {"bought": qty, "recount": qty - stock}.get(reason, -qty)
            if reason in ("used", "wasted") and qty > stock:
                form.add_error("quantity", f"Only {stock:f} {item.unit} in stock.".replace(".000", ""))
            elif change == 0:
                form.add_error("quantity", "Stock is already that number.")
            else:
                StockEntry.objects.create(
                    restaurant=restaurant, item=item, change=change, reason=reason,
                    note=form.cleaned_data["note"].strip(), created_by=request.user,
                )
                messages.success(request, "Saved.")
                return redirect("orders:inventory_item", pk=item.pk)
    stock = stock_of(item)
    return render(request, "orders/inventory_item.html", {
        "item": item, "stock": stock, "low": item.low_level > 0 and stock <= item.low_level, "form": form,
        "history": StockEntry.objects.filter(item=item).select_related("created_by")[:30],
    })
