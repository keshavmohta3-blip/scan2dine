from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import qr
from .decorators import restaurant_owner_required
from .models import DiningTable, QRCode
from .table_forms import TableForm


@restaurant_owner_required
def table_list(request):
    restaurant = request.restaurant
    tables = DiningTable.objects.for_restaurant(restaurant)

    if request.method == "POST":
        form = TableForm(request.POST, restaurant=restaurant)
        if form.is_valid():
            try:
                with transaction.atomic():
                    table = form.save()
            except IntegrityError:  # double click: the same number was saved a moment ago
                form.add_error("number", "This table number already exists.")
            else:
                messages.success(request, f"Table {table.number} added.")
                return redirect("restaurants:tables")
    else:
        last = tables.aggregate(Max("number"))["number__max"] or 0
        form = TableForm(restaurant=restaurant, initial={"number": last + 1})

    takeaway, _ = QRCode.objects.get_or_create(restaurant=restaurant, kind=QRCode.Kind.TAKEAWAY)
    return render(
        request,
        "restaurants/tables.html",
        {
            "restaurant": restaurant,
            "tables": tables,
            "form": form,
            "takeaway": takeaway,
            "takeaway_public_url": takeaway.url_for_request(request),
        },
    )


@restaurant_owner_required
def table_edit(request, pk):
    table = get_object_or_404(DiningTable, pk=pk, restaurant=request.restaurant)
    form = TableForm(request.POST or None, instance=table, restaurant=request.restaurant)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Table {table.number} updated.")
        return redirect("restaurants:tables")
    return render(request, "restaurants/table_edit.html", {"form": form, "table": table})


@restaurant_owner_required
@require_POST
def table_delete(request, pk):
    table = get_object_or_404(DiningTable, pk=pk, restaurant=request.restaurant)
    number = table.number
    table.delete()
    messages.success(request, f"Table {number} removed. Its printed QR code no longer works.")
    return redirect("restaurants:tables")


def _download(request, qr_code, fmt, restaurant, heading, subtitle, file_stem):
    public_url = qr_code.url_for_request(request)
    if fmt == "png":
        data, content_type = qr.png_bytes(public_url), "image/png"
    elif fmt == "pdf":
        data = qr.pdf_bytes(restaurant.name, heading, subtitle, public_url)
        content_type = "application/pdf"
    else:
        raise Http404
    response = HttpResponse(data, content_type=content_type)
    mode = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = f'{mode}; filename="{file_stem}.{fmt}"'
    return response


@restaurant_owner_required
@never_cache
def table_qr(request, pk, fmt):
    restaurant = request.restaurant
    table = get_object_or_404(DiningTable, pk=pk, restaurant=restaurant)
    qr_code, _ = QRCode.objects.get_or_create(
        restaurant=restaurant, table=table, kind=QRCode.Kind.TABLE
    )
    return _download(
        request, qr_code, fmt, restaurant,
        f"Table {table.number}", "Scan to order", f"{restaurant.slug}-table-{table.number}",
    )


@restaurant_owner_required
@never_cache
def takeaway_qr(request, fmt):
    restaurant = request.restaurant
    qr_code, _ = QRCode.objects.get_or_create(restaurant=restaurant, kind=QRCode.Kind.TAKEAWAY)
    return _download(
        request, qr_code, fmt, restaurant,
        "Takeaway", "Scan to order for pickup", f"{restaurant.slug}-takeaway",
    )
