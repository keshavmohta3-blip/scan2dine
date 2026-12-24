from django import forms
from django.core.files.uploadedfile import UploadedFile

from menu.forms import optimise_image

from .models import Restaurant


class ProfileForm(forms.ModelForm):
    """Owner edits the restaurant's details. The slug (used inside printed QR codes) never changes."""

    class Meta:
        model = Restaurant
        fields = ["name", "phone", "address", "city", "logo"]
        labels = {"name": "Restaurant name", "phone": "Restaurant mobile number", "logo": "Logo"}
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name != "logo":
                field.widget.attrs.setdefault("class", "form-control")
        self.fields["logo"].widget.attrs["class"] = "form-control"

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # a new upload is a real file; "keep" is the old FieldFile and "remove" is False
        if isinstance(logo, UploadedFile):
            return optimise_image(logo)
        return logo
