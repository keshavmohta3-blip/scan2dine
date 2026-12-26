from datetime import date, timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from restaurants.decorators import restaurant_owner_required

from .models import Attendance, Employee, SalaryPayment
from .payroll import month_summary

BACK_DAYS = 62
MONEY = {"max_digits": 10, "decimal_places": 2, "min_value": Decimal("0"), "max_value": Decimal("1000000")}


def _field(attrs=None):
    return {"class": "form-control", **(attrs or {})}


class EmployeeForm(forms.Form):
    name = forms.CharField(max_length=60, widget=forms.TextInput(attrs=_field({"placeholder": "Ramesh"})))
    job = forms.CharField(required=False, max_length=40, widget=forms.TextInput(attrs=_field({"placeholder": "Cook"})))
    monthly_salary = forms.DecimalField(label="Salary per month", widget=forms.NumberInput(attrs=_field({"inputmode": "decimal"})), **MONEY)
    joined = forms.DateField(label="Joined on", initial=timezone.localdate, widget=forms.DateInput(attrs=_field({"type": "date"}), format="%Y-%m-%d"))

    def __init__(self, restaurant, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Employee.objects.filter(restaurant=self.restaurant, name__iexact=name).exists():
            raise forms.ValidationError("Someone with this name is already in your team.")
        return name

    def clean_joined(self):
        joined = self.cleaned_data["joined"]
        if joined > timezone.localdate() + timedelta(days=31) or joined.year < 2000:
            raise forms.ValidationError("Enter a sensible date.")
        return joined


class PaymentForm(forms.Form):
    kind = forms.ChoiceField(choices=SalaryPayment.Kind.choices, widget=forms.Select(attrs={"class": "form-select"}))
    amount = forms.DecimalField(widget=forms.NumberInput(attrs=_field({"inputmode": "decimal"})), **MONEY)
    note = forms.CharField(required=False, max_length=100, widget=forms.TextInput(attrs=_field({"placeholder": "Optional"})))

    def clean_amount(self):
        if self.cleaned_data["amount"] <= 0:
            raise forms.ValidationError("Enter more than 0.")
        return self.cleaned_data["amount"]



@restaurant_owner_required
def team(request):
    restaurant = request.restaurant
    form = EmployeeForm(restaurant, request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            Employee.objects.create(restaurant=restaurant, name=d["name"], job=d["job"].strip(), monthly_salary=d["monthly_salary"], joined=d["joined"])
        except IntegrityError:  # same name added twice at the same moment
            form.add_error("name", "Someone with this name is already in your team.")
        else:
            messages.success(request, f"Added {d['name']}.")
            return redirect("orders:team")
    first = timezone.localdate().replace(day=1)
    # shortcut: one small query set per person, fine for a team of a few dozen
    rows = [{"e": e, "due": month_summary(e, first)["due"]} for e in Employee.objects.filter(restaurant=restaurant)]
    rows.sort(key=lambda r: (not r["e"].is_active, r["e"].name.lower()))
    return render(request, "orders/team.html", {"rows": rows, "form": form, "month": first})


@restaurant_owner_required
def attendance(request):
    restaurant = request.restaurant
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("d") or request.POST.get("d") or "")
    except ValueError:
        day = today
    day = max(min(day, today), today - timedelta(days=BACK_DAYS))
    staff = list(Employee.objects.filter(restaurant=restaurant, is_active=True, joined__lte=day))
    if request.method == "POST":
        valid = set(Attendance.Status.values)
        with transaction.atomic():
            for e in staff:
                status = request.POST.get(f"s_{e.pk}")
                if status in valid:
                    Attendance.objects.update_or_create(employee=e, day=day, defaults={"restaurant": restaurant, "status": status})
        messages.success(request, f"Saved attendance for {day:%d %b}.")
        return redirect(f"{request.path}?d={day.isoformat()}")
    saved = dict(Attendance.objects.filter(restaurant=restaurant, day=day).values_list("employee_id", "status"))
    return render(request, "orders/attendance.html", {
        "rows": [{"e": e, "status": saved.get(e.pk, "present")} for e in staff],
        "day": day, "statuses": Attendance.Status.choices,
        "prev": day - timedelta(days=1) if day > today - timedelta(days=BACK_DAYS) else None,
        "next": day + timedelta(days=1) if day < today else None,
    })



@restaurant_owner_required
def employee(request, pk):
    restaurant = request.restaurant
    person = get_object_or_404(Employee, pk=pk, restaurant=restaurant)
    this_month = timezone.localdate().replace(day=1)
    try:
        year, month = map(int, request.GET.get("m", "").split("-"))
        first = min(date(year, month, 1), this_month)
    except ValueError:
        first = this_month
    form = PaymentForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("action") == "toggle":
            person.is_active = not person.is_active
            person.save(update_fields=["is_active"])
            return redirect("orders:employee", pk=pk)
        if form.is_valid():
            SalaryPayment.objects.create(
                restaurant=restaurant, employee=person, month=first, kind=form.cleaned_data["kind"],
                amount=form.cleaned_data["amount"], note=form.cleaned_data["note"].strip(), created_by=request.user,
            )
            messages.success(request, "Payment saved.")
            return redirect(f"{request.path}?m={first:%Y-%m}")
    last = first.replace(day=28) + timedelta(days=4)
    return render(request, "orders/employee.html", {
        "p": person, "first": first, "s": month_summary(person, first), "form": form,
        "prev": (first - timedelta(days=1)).replace(day=1),
        "next": last.replace(day=1) if first < this_month else None,
        "marks": person.marks.filter(day__year=first.year, day__month=first.month).exclude(status="present"),
        "payments": person.payments.filter(month=first).select_related("created_by"),
    })
