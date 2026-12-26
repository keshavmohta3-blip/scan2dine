from calendar import monthrange
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum

CENT = Decimal("0.01")
HALF = Decimal("0.5")


def month_summary(employee, first):
    """What the employee earned in the month starting `first`, what was paid, what is still due.
    shortcut: days before `joined` are not paid; a day an employee left is not tracked, switch them off at month end."""
    days = monthrange(first.year, first.month)[1]
    last = first.replace(day=days)
    marks = Counter(employee.marks.filter(day__range=(first, last)).values_list("status", flat=True))
    not_yet_joined = min(max((employee.joined - first).days, 0), days)
    eligible = days - not_yet_joined
    lost = min(Decimal(marks["absent"]) + HALF * marks["half"], Decimal(eligible))
    earned = (employee.monthly_salary / days * (eligible - lost)).quantize(CENT, ROUND_HALF_UP)
    paid = employee.payments.filter(month=first).aggregate(s=Sum("amount"))["s"] or Decimal("0")
    return {
        "days": days, "marks": marks, "eligible": eligible, "lost": lost,
        "earned": earned, "paid": paid, "due": earned - paid,
    }
