from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from restaurants.decorators import restaurant_owner_required

from .dayclose import day_numbers
from .models import DayClose


class CloseForm(forms.Form):
    cash_counted = forms.DecimalField(
        label="Cash counted in the drawer", min_value=Decimal("0"), max_value=Decimal("9999999"),
        max_digits=10, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0", "inputmode": "decimal"}),
    )
    note = forms.CharField(
        label="Note (optional)", required=False, max_length=200,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Gave Rs 50 change to the delivery boy"}),
    )


@restaurant_owner_required
def day_close(request):
    restaurant = request.restaurant
    today = timezone.localdate()  # shortcut: only today can be closed; a day nobody closed is simply skipped
    closed = DayClose.objects.filter(restaurant=restaurant, date=today).first()
    form = CloseForm(request.POST or None)

    if request.method == "POST":
        if closed:
            messages.info(request, "Today is already closed.")
            return redirect("orders:day_close")
        if form.is_valid():
            # the expected numbers are worked out here from our own data, never taken from the browser
            try:
                with transaction.atomic():
                    DayClose.objects.create(
                        restaurant=restaurant, date=today, closed_by=request.user,
                        cash_counted=form.cleaned_data["cash_counted"], note=form.cleaned_data["note"].strip(),
                        **day_numbers(restaurant, today),
                    )
            except IntegrityError:  # double click: the day was closed a moment ago
                messages.info(request, "Today is already closed.")
            else:
                messages.success(request, "Day closed.")
            return redirect("orders:day_close")

    numbers = closed or day_numbers(restaurant, today)
    history = DayClose.objects.filter(restaurant=restaurant).exclude(date=today).select_related("closed_by")[:30]
    return render(request, "orders/day_close.html", {
        "today": today, "closed": closed, "n": numbers, "form": form, "history": history,
    })
