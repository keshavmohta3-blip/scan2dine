import io
import uuid

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import MenuCategory, MenuItem

MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB, phone photos are big
MAX_SIDE = 900  # pixels, enough for a food card on a phone
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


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
        fields = ["name", "sort_order", "is_active"]
        labels = {"name": "Category name", "is_active": "Show to customers"}
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Starters"}),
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


class MenuItemForm(forms.ModelForm):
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

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and hasattr(image, "image"):  # only a freshly uploaded photo has .image
            return optimise_image(image)
        return image
