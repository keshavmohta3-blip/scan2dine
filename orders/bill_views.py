from django.shortcuts import get_object_or_404, render

from restaurants.decorators import restaurant_required

from .billing import invoice_number, tax_split
from .models import Order


@restaurant_required
def bill(request, pk):
    # only this restaurant's own orders, and a cancelled order has no bill
    order = get_object_or_404(
        Order.objects.prefetch_related("items").exclude(status=Order.Status.CANCELLED),
        pk=pk, restaurant=request.restaurant,
    )
    split = tax_split(order.total, request.restaurant.gst_rate)
    gst = None
    if split:
        gst = {"taxable": split[0], "cgst": split[1], "sgst": split[2], "half_rate": request.restaurant.gst_rate / 2}
    return render(request, "orders/bill.html", {
        "order": order, "restaurant": request.restaurant, "gst": gst,
        "invoice": invoice_number(order), "is_tax_invoice": bool(gst and request.restaurant.gstin),
    })
