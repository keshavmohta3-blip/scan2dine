from decimal import Decimal

from django import forms
from django.core.files.uploadedfile import UploadedFile

from menu.forms import optimise_image

from .models import Restaurant


RANGE_CHOICES = [(0, "Off (anyone with the QR can order)"), (50, "50 metres"), (100, "100 metres"),
                 (200, "200 metres"), (300, "300 metres"), (500, "500 metres")]


class ProfileForm(forms.ModelForm):
    """Owner edits the restaurant's details. The slug (used inside printed QR codes) never changes."""

    class Meta:
        model = Restaurant
        fields = ["name", "phone", "address", "city", "logo", "gstin", "gst_rate", "latitude", "longitude", "order_range_m"]
        labels = {"name": "Restaurant name", "phone": "Restaurant mobile number", "logo": "Logo",
                  "gstin": "GSTIN (optional)", "gst_rate": "GST % included in your menu prices",
                  "order_range_m": "Dine-in orders only inside this distance"}
        help_texts = {"gstin": "Printed on the bill. Leave empty if you have none.",
                      "gst_rate": "0 = no GST shown on the bill. 5 is common for restaurants.",
                      "order_range_m": "Stops people from ordering from outside after taking a photo of your QR. Takeaway is never affected."}
        widgets = {"address": forms.Textarea(attrs={"rows": 2}),
                   "latitude": forms.HiddenInput(), "longitude": forms.HiddenInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gst_rate"].required = False
        self.fields["order_range_m"].required = False
        self.fields["order_range_m"].widget = forms.Select(choices=RANGE_CHOICES)
        for name, field in self.fields.items():
            if name != "logo":
                field.widget.attrs.setdefault("class", "form-select" if name == "order_range_m" else "form-control")
        self.fields["logo"].widget.attrs["class"] = "form-control"

    def clean_gstin(self):
        return self.cleaned_data["gstin"].strip().upper()

    def clean_gst_rate(self):
        return self.cleaned_data["gst_rate"] or Decimal("0")

    def clean_order_range_m(self):
        return self.cleaned_data["order_range_m"] or 0

    def clean(self):
        data = super().clean()
        if data.get("order_range_m") and (data.get("latitude") is None or data.get("longitude") is None):
            self.add_error("order_range_m", "First press \"Use my current location\" while you are inside the restaurant.")
        return data

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # a new upload is a real file; "keep" is the old FieldFile and "remove" is False
        if isinstance(logo, UploadedFile):
            return optimise_image(logo)
        return logo
