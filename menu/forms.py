import io
import uuid
from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import MenuCategory, MenuItem

MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB, phone photos are big
MAX_SIDE = 900  # pixels, enough for a food card on a phone
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_OPTIONS = 5


def optimise_image(upload):
    """Checks a new photo, fixes phone rotation, shrinks it and returns a small JPEG."""
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError("The photo is too big. Please use a photo under 8 MB.")
    if upload.image.format not in ALLOWED_FORMATS:
        raise ValidationError("Please upload a JPG, PNG or WEBP photo.")
    try:
        upload.seek(0)
        image = ImageOps.exif_transpose(Image.open(upload))
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        if image.mode in ("RGBA", "LA", "P"):  # see-through photos get a white background
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.split()[-1])
        else:
            image = image.convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=85, optimize=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("This photo could not be read. Please try another one.")
    # our own random file name: no odd characters, no clash with another upload
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


class CategoryForm(forms.ModelForm):
    class Meta:
        model = MenuCategory
        fields = ["name", "station", "sort_order", "is_active"]
        labels = {"name": "Category name", "station": "Kitchen station (optional)", "is_active": "Show to customers"}
        help_texts = {"station": "Which part of the kitchen cooks this, like Tandoor or Bar. Leave empty for the main kitchen."}
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Starters"}),
            "station": forms.TextInput(attrs={"class": "form-control", "placeholder": "Tandoor"}),
            "sort_order": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, restaurant, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        self.instance.restaurant = restaurant

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        clash = MenuCategory.objects.for_restaurant(self.restaurant).filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError(f'You already have a category called "{name}".')
        return name


    def clean_station(self):
        station = " ".join(self.cleaned_data["station"].split())
        if station and not all(c.isalnum() or c == " " for c in station):
            raise ValidationError("Use only letters, numbers and spaces.")
        # "tandoor" and "Tandoor" are one station: keep the spelling already in use
        same = MenuCategory.objects.for_restaurant(self.restaurant).filter(station__iexact=station).exclude(station="").first()
        return same.station if same else station


class MenuItemForm(forms.ModelForm):
    options_text = forms.CharField(
        required=False,
        label="Sizes (optional)",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Half = 120\nFull = 220"}),
        help_text="One size per line, like: Half = 120. Leave empty if the dish has one price.",
    )
    field_order = ["category", "name", "description", "price", "options_text", "food_type", "image", "is_available"]

    class Meta:
        model = MenuItem
        fields = ["category", "name", "description", "price", "food_type", "image", "is_available"]
        labels = {
            "food_type": "Veg or non-veg",
            "image": "Photo (optional)",
            "is_available": "Available today",
            "price": "Price (INR)",
        }
        widgets = {
            "category": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(
                attrs={"class": "form-control", "rows": 2, "maxlength": 500}
            ),
            "price": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0.01"}
            ),
            "food_type": forms.Select(attrs={"class": "form-select"}),
            "image": forms.ClearableFileInput(
                attrs={"class": "form-control", "accept": "image/png,image/jpeg,image/webp"}
            ),
            "is_available": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, restaurant, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        self.instance.restaurant = restaurant
        # the drop-down only offers THIS restaurant's categories
        self.fields["category"].queryset = MenuCategory.objects.for_restaurant(restaurant)
        self.fields["category"].empty_label = "Choose a category"
        self.fields["price"].required = False  # with sizes, the price is the lowest size
        if self.instance.pk and self.instance.options:
            self.fields["options_text"].initial = "\n".join(
                f'{o["name"]} = {o["price"]}' for o in self.instance.options
            )

    def clean_options_text(self):
        options, seen = [], set()
        for line in self.cleaned_data["options_text"].replace(",", "\n").splitlines():
            if not line.strip():
                continue
            name, sep, price = line.partition("=")
            name = " ".join(name.split())
            if not sep or not name or len(name) > 30 or "|" in name:
                raise ValidationError("Write each size like this: Half = 120")
            try:
                value = Decimal(price.strip())
            except InvalidOperation:
                value = None
            if value is None or not value.is_finite() or not 0 < value <= 99999 or value != value.quantize(Decimal("0.01")):
                raise ValidationError(f'The price for "{name}" must be an amount like 120 or 120.50.')
            if name.lower() in seen:
                raise ValidationError(f'"{name}" is listed twice.')
            seen.add(name.lower())
            options.append({"name": name, "price": str(value.quantize(Decimal("0.01")))})
        if len(options) == 1:
            raise ValidationError("Add at least two sizes, or leave this empty.")
        if len(options) > MAX_OPTIONS:
            raise ValidationError(f"You can add up to {MAX_OPTIONS} sizes.")
        return options

    def clean(self):
        data = super().clean()
        options = data.get("options_text") or []
        if options:
            data["price"] = min(Decimal(o["price"]) for o in options)
        elif not data.get("price") and "price" not in self.errors:
            self.add_error("price", "Enter a price, or add sizes below.")
        self.instance.options = options
        return data

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and hasattr(image, "image"):  # only a freshly uploaded photo has .image
            return optimise_image(image)
        return image
