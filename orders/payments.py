from urllib.parse import quote

from .models import PaymentSettings


def upi_id_for(restaurant):
    """The restaurant's UPI ID, or an empty string when UPI is switched off."""
    return (
        PaymentSettings.objects.filter(restaurant=restaurant).values_list("upi_id", flat=True).first() or ""
    )


def upi_link(order, upi_id):
    """A upi://pay link. Phones open the user's UPI app with the amount already filled in."""
    params = [
        ("pa", quote(upi_id, safe="@")),
        ("pn", quote(order.restaurant.name, safe="")),
        ("am", f"{order.total:.2f}"),
        ("cu", "INR"),
        ("tn", quote(f"Order {order.order_number}", safe="")),
    ]
    return "upi://pay?" + "&".join(f"{key}={value}" for key, value in params)
