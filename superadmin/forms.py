from django import forms


class PaymentForm(forms.Form):
    amount = forms.DecimalField(
        min_value=0.01, max_value=99999, max_digits=7, decimal_places=2, label="Amount received (Rs)",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    days = forms.IntegerField(
        min_value=1, max_value=366, initial=30, label="Days of service",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    note = forms.CharField(
        max_length=200, required=False, label="Note (optional)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "UPI ref, cash, ..."}),
    )


class FreeDaysForm(forms.Form):
    days = forms.IntegerField(
        min_value=1, max_value=90, initial=7, label="Free days",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
