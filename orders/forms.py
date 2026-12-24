from django import forms

from .models import PaymentSettings


class PaymentSettingsForm(forms.ModelForm):
    class Meta:
        model = PaymentSettings
        fields = ["upi_id"]
        labels = {"upi_id": "UPI ID"}
        widgets = {
            "upi_id": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "yourname@bank", "autocomplete": "off"}
            )
        }

    def clean_upi_id(self):
        return self.cleaned_data["upi_id"].strip()
