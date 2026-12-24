from decimal import Decimal

from django import forms
from django.core.files.uploadedfile import UploadedFile

from menu.forms import optimise_image

from .models import Restaurant


class ProfileForm(forms.ModelForm):
    """Owner edits the restaurant's details. The slug (used inside printed QR codes) never changes."""

    class Meta:
        model = Restaurant
        fields = ["name", "phone", "address", "city", "logo", "gstin", "gst_rate"]
        labels = {"name": "Restaurant name", "phone": "Restaurant mobile number", "logo": "Logo",
                  "gstin": "GSTIN (optional)", "gst_rate": "GST % included in your menu prices"}
        help_texts = {"gstin": "Printed on the bill. Leave empty if you have none.",
                      "gst_rate": "0 = no GST shown on the bill. 5 is common for restaurants."}
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gst_rate"].required = False
        for name, field in self.fields.items():
            if name != "logo":
                field.widget.attrs.setdefault("class", "form-control")
        self.fields["logo"].widget.attrs["class"] = "form-control"

    def clean_gstin(self):
        return self.cleaned_data["gstin"].strip().upper()

    def clean_gst_rate(self):
        return self.cleaned_data["gst_rate"] or Decimal("0")

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # a new upload is a real file; "keep" is the old FieldFile and "remove" is False
        if isinstance(logo, UploadedFile):
            return optimise_image(logo)
        return logo
