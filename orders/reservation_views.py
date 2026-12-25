from datetime import datetime, time, timedelta

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from restaurants.decorators import restaurant_required
from restaurants.models import DiningTable

from .models import Reservation
from .services import PHONE

# shortcut: every booking holds its table for 90 minutes; make it a restaurant setting if owners ask for their own
HOLD = timedelta(minutes=90)
GRACE = timedelta(minutes=15)  # a booking can be entered up to 15 minutes after its time (guests already at the door)
MAX_DAYS_AHEAD = 90
UPCOMING_DAYS = 30


def _midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


class ReservationForm(forms.ModelForm):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}))
    time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time", "class": "form-control"}))

    class Meta:
        model = Reservation
        fields = ["name", "phone", "party_size", "table", "note"]
        labels = {"name": "Guest name", "phone": "Mobile number", "party_size": "People", "note": "Note (optional)"}
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": 80}),
            "phone": forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "maxlength": 10}),
            "party_size": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 50}),
            "table": forms.Select(attrs={"class": "form-select"}),
            "note": forms.TextInput(attrs={"class": "form-control", "placeholder": "Birthday, high chair ..."}),
        }

    field_order = ["name", "phone", "party_size", "date", "time", "table", "note"]

    def __init__(self, *args, restaurant, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        self.instance.restaurant = restaurant
        # only this restaurant's tables can be chosen, so an id from another restaurant is refused
        self.fields["table"].queryset = DiningTable.objects.filter(restaurant=restaurant, is_active=True)
        self.fields["table"].empty_label = "No table yet"
        self.fields["table"].required = False
        self.fields["party_size"].min_value = 1
        self.initial.setdefault("date", timezone.localdate())

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not PHONE.match(phone):
            raise ValidationError("Enter a 10 digit mobile number.")
        return phone

    def clean_party_size(self):
        size = self.cleaned_data["party_size"]
        if not 1 <= size <= 50:
            raise ValidationError("Party size must be between 1 and 50.")
        return size

    def clean(self):
        data = super().clean()
        day, at, table = data.get("date"), data.get("time"), data.get("table")
        if not day or not at:
            return data
        starts = timezone.make_aware(datetime.combine(day, at))
        now = timezone.now()
        if starts < now - GRACE:
            self.add_error("time", "This time has already passed.")
        elif starts > now + timedelta(days=MAX_DAYS_AHEAD):
            self.add_error("date", f"Bookings open only {MAX_DAYS_AHEAD} days ahead.")
        elif table and Reservation.objects.filter(
            restaurant=self.restaurant, table=table, status=Reservation.Status.BOOKED,
            starts_at__gt=starts - HOLD, starts_at__lt=starts + HOLD,
        ).exists():
            self.add_error("table", f"Table {table.number} is already booked around this time.")
        self.instance.starts_at = starts
        return data


@restaurant_required
def reservations(request):
    restaurant = request.restaurant
    form = ReservationForm(request.POST or None, restaurant=restaurant)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Reservation saved.")
        return redirect("orders:reservations")

    today = timezone.localdate()
    start, tomorrow = _midnight(today), _midnight(today + timedelta(days=1))
    mine = Reservation.objects.filter(restaurant=restaurant).select_related("table")
    return render(request, "orders/reservations.html", {
        "form": form,
        "today": today,
        "todays": mine.filter(starts_at__gte=start, starts_at__lt=tomorrow),
        "upcoming": mine.filter(
            starts_at__gte=tomorrow, starts_at__lt=tomorrow + timedelta(days=UPCOMING_DAYS),
            status=Reservation.Status.BOOKED,
        ),
    })


@restaurant_required
@require_POST
def reservation_status(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk, restaurant=request.restaurant)
    to = request.POST.get("to")
    # only a booking that is still waiting can move on
    if reservation.status == Reservation.Status.BOOKED and to in (
        Reservation.Status.SEATED, Reservation.Status.CANCELLED, Reservation.Status.NO_SHOW
    ):
        reservation.status = to
        reservation.save(update_fields=["status"])
    return redirect("orders:reservations")
