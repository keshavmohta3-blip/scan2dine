from django.shortcuts import render
from django.utils import timezone

from restaurants.decorators import restaurant_owner_required

from .reports import build_report, parse_range


@restaurant_owner_required
def report(request):
    first, last, key = parse_range(request.GET)
    data = build_report(request.restaurant, first, last)
    return render(
        request,
        "orders/report.html",
        {"restaurant": request.restaurant, "first": first, "last": last, "key": key,
         "today": timezone.localdate(), **data},
    )
