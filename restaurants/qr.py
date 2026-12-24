import io

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

BRAND = HexColor("#c8321f")
GREY = HexColor("#555555")


def png_bytes(url):
    """The QR code image (PNG) for a web address."""
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    return buffer.getvalue()


def _latin(text):
    # shortcut: the built-in PDF font has no Hindi letters, they print as "?",
    # upgrade by registering a TTF font (for example Noto Sans) when a restaurant needs it.
    return text.encode("latin-1", "replace").decode("latin-1")


def _fit(text, font, start_size, max_width, min_size=6):
    size = start_size
    while size > min_size and stringWidth(text, font, size) > max_width:
        size -= 1
    return size


def pdf_bytes(restaurant_name, heading, subtitle, url):
    """A ready-to-print A5 page: restaurant name, table number, QR, 'Scan to order'."""
    width, height = A5
    usable = width - 30 * mm
    name, heading, subtitle = _latin(restaurant_name), _latin(heading), _latin(subtitle)

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A5)
    pdf.setTitle(f"{name} - {heading}")

    # red band with the restaurant name
    band = 42 * mm
    pdf.setFillColor(BRAND)
    pdf.rect(0, height - band, width, band, stroke=0, fill=1)
    pdf.setFillColor(white)
    size = _fit(name, "Helvetica-Bold", 28, usable)
    pdf.setFont("Helvetica-Bold", size)
    pdf.drawCentredString(width / 2, height - band / 2 - size / 3, name)

    pdf.setFillColor(black)
    size = _fit(heading, "Helvetica-Bold", 44, usable)
    pdf.setFont("Helvetica-Bold", size)
    pdf.drawCentredString(width / 2, height - band - 18 * mm, heading)

    qr_size = 90 * mm
    pdf.drawImage(
        ImageReader(io.BytesIO(png_bytes(url))),
        (width - qr_size) / 2, 46 * mm, qr_size, qr_size,
    )

    size = _fit(subtitle, "Helvetica-Bold", 20, usable)
    pdf.setFont("Helvetica-Bold", size)
    pdf.drawCentredString(width / 2, 36 * mm, subtitle)

    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 11)
    pdf.drawCentredString(width / 2, 28 * mm, "1. Scan    2. Choose dishes    3. Place order")

    size = _fit(url, "Helvetica", 7, usable)
    pdf.setFont("Helvetica", size)
    pdf.drawCentredString(width / 2, 16 * mm, url)
    pdf.setFont("Helvetica", 7)
    pdf.drawCentredString(width / 2, 11 * mm, "Powered by Scan2Dine")

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()