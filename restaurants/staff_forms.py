from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from restaurants.models import RestaurantUser

User = get_user_model()

MAX_STAFF = 10


class StaffForm(forms.Form):
    name = forms.CharField(max_length=150, label="Staff name")
    email = forms.EmailField(label="Login email")
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput)

    def __init__(self, *args, restaurant, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if (
            User.objects.filter(email__iexact=email).exists()
            or User.objects.filter(username__iexact=email).exists()
        ):
            raise ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        if RestaurantUser.objects.filter(
            restaurant=self.restaurant, role=RestaurantUser.Role.STAFF
        ).count() >= MAX_STAFF:
            raise ValidationError(f"You can add up to {MAX_STAFF} staff logins.")
        password1 = data.get("password1")
        password2 = data.get("password2")
        if password1 and password2:
            if password1 != password2:
                self.add_error("password2", "The two passwords do not match.")
            else:
                try:
                    validate_password(password1)
                except ValidationError as error:
                    self.add_error("password1", error)
        return data

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(
            username=data["email"],
            email=data["email"],
            password=data["password1"],
            first_name=data["name"],
        )
        RestaurantUser.objects.create(
            user=user,
            restaurant=self.restaurant,
            role=RestaurantUser.Role.STAFF,
        )
        return user
