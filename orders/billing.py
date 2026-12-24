from decimal import ROUND_HALF_UP, Decimal

PAISE = Decimal("0.01")


def tax_split(total, rate):
    """Menu prices already include GST. Returns (taxable, cgst, sgst) that add up to total, or None if rate is 0."""
    rate = Decimal(rate or 0)
    if rate <= 0:
        return None
    half = (total * rate / (100 + rate) / 2).quantize(PAISE, ROUND_HALF_UP)
    return total - half * 2, half, half


def invoice_number(order):
    # shortcut: this is the order number, so a cancelled order leaves a gap; a strict GST series comes later
    return f"INV-{order.order_number:05d}"
