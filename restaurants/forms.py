from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Restaurant, RestaurantUser, Subscription, phone_validator

User = get_user_model()

MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2 MB


class RestaurantRegistrationForm(forms.Form):
    restaurant_name = forms.CharField(max_length=120)
    phone = forms.CharField(
        max_length=10, validators=[phone_validator], label="Restaurant mobile number"
    )
    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))
    city = forms.CharField(max_length=80, initial="Delhi")
    logo = forms.ImageField(required=False, label="Logo (optional, max 2 MB)")
    owner_name = forms.CharField(max_length=150, label="Your name")
    email = forms.EmailField(label="Your email (you will log in with this)")
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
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

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and logo.size > MAX_LOGO_BYTES:
            raise ValidationError("The logo is too big. Please use an image under 2 MB.")
        return logo

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "The two passwords do not match.")
            else:
                try:
                    validate_password(p1)
                except ValidationError as error:
                    self.add_error("password1", error)
        return data

    @transaction.atomic
    def save(self):
        """Creates user + restaurant + owner link + free trial, all or nothing."""
        d = self.cleaned_data
        user = User.objects.create_user(
            username=d["email"],
            email=d["email"],
            password=d["password1"],
            first_name=d["owner_name"],
            phone=d["phone"],
        )
        restaurant = Restaurant.objects.create(
            name=d["restaurant_name"],
            phone=d["phone"],
            address=d["address"],
            city=d["city"],
            email=d["email"],
            logo=d.get("logo") or "",
        )
        RestaurantUser.objects.create(
            user=user, restaurant=restaurant, role=RestaurantUser.Role.OWNER
        )
        Subscription.start_trial(restaurant)
        return user
