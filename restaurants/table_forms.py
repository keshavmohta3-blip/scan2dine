from django import forms
from django.core.exceptions import ValidationError

from .models import DiningTable


class TableForm(forms.ModelForm):
    """
    Add form: table number + optional name.
    Edit form: name + active switch only. The number can NOT change,
    because it is printed inside the QR code.
    """

    class Meta:
        model = DiningTable
        fields = ["number", "label", "is_active"]
        labels = {
            "number": "Table number",
            "label": "Name (optional)",
            "is_active": "Active (customers can order from this table)",
        }
        widgets = {
            "number": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 999}),
            "label": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, restaurant, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        self.instance.restaurant = restaurant
        if self.instance.pk:
            del self.fields["number"]
        else:
            del self.fields["is_active"]

    def clean_number(self):
        number = self.cleaned_data["number"]
        if DiningTable.objects.filter(restaurant=self.restaurant, number=number).exists():
            raise ValidationError(f"Table {number} already exists.")
        return number
