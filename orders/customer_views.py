from urllib.parse import quote

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render

from restaurants.decorators import restaurant_owner_required
from restaurants.models import Restaurant

from .customers import customer_row, customer_rows, points_value
from .models import LoyaltyRedemption, Order
from .services import PHONE

LIST_LIMIT = 200


class RedeemForm(forms.Form):
    points = forms.IntegerField(
        min_value=1, max_value=1000000, label="Points to redeem",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "inputmode": "numeric"}),
    )
    note = forms.CharField(
        required=False, max_length=100, label="Note (optional)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Rs 50 off on bill 112"}),
    )


@restaurant_owner_required
def customers(request):
    search = request.GET.get("q", "").strip()[:40]
    rows = customer_rows(request.restaurant, search)
    return render(request, "orders/customers.html", {
        "rows": rows[:LIST_LIMIT], "total": len(rows), "search": search,
        "repeat": sum(1 for r in rows if r["orders"] > 1),
    })


@restaurant_owner_required
def customer_detail(request, phone):
    restaurant = request.restaurant
    row = customer_row(restaurant, phone) if PHONE.match(phone) else None
    if row is None:
        raise Http404
    form = RedeemForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # lock, then look at the balance again: two people redeeming at once cannot spend the same points
            Restaurant.objects.select_for_update().get(pk=restaurant.pk)
            balance = customer_row(restaurant, phone)["points"]
            points = form.cleaned_data["points"]
            if points > balance:
                form.add_error("points", f"This customer has only {balance} points.")
            else:
                LoyaltyRedemption.objects.create(
                    restaurant=restaurant, phone=phone, points=points,
                    note=form.cleaned_data["note"].strip(), created_by=request.user,
                )
                messages.success(request, f"Redeemed {points} points. Give Rs {points_value(points):.2f} off the bill.")
                return redirect("orders:customer", phone=phone)
        row = customer_row(restaurant, phone)
    text = f"Hi {row['name']}, thank you for visiting {restaurant.name}!"
    if row["points"]:
        text += f" You have {row['points']} points, worth Rs {points_value(row['points']):.2f} off your next bill."
    return render(request, "orders/customer_detail.html", {
        "c": row, "form": form, "value": points_value(row["points"]),
        "wa_link": f"https://wa.me/91{phone}?text={quote(text)}",
        "orders": Order.objects.filter(restaurant=restaurant, customer_phone=phone).exclude(status=Order.Status.CANCELLED)[:10],
        "history": LoyaltyRedemption.objects.filter(restaurant=restaurant, phone=phone).select_related("created_by")[:20],
    })
