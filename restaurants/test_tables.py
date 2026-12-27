import io

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import DiningTable, QRCode, Restaurant, RestaurantUser

User = get_user_model()
PASSWORD = "Str0ng-Pass-123"


def register(client, name, email):
    client.post(
        reverse("restaurants:register"),
        {
            "restaurant_name": name, "phone": "9876543210", "address": "12 Main Road",
            "city": "Delhi", "owner_name": "Owner", "email": email,
            "password1": PASSWORD, "password2": PASSWORD,
        },
    )


def add_table(client, number, label=""):
    return client.post(reverse("restaurants:tables"), {"number": number, "label": label})


class TableManagementTests(TestCase):
    def setUp(self):
        self.client_a = Client()
        register(self.client_a, "Alpha Cafe", "a@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")

    def test_add_table_creates_table_and_qr_record(self):
        response = add_table(self.client_a, 5, "Window")
        self.assertRedirects(response, reverse("restaurants:tables"))
        table = DiningTable.objects.get(restaurant=self.alpha, number=5)
        self.assertEqual(table.label, "Window")
        self.assertEqual(table.qr_code.kind, QRCode.Kind.TABLE)
        self.assertEqual(table.qr_code.path, "/restaurant/alpha-cafe/table/5/")

    @override_settings(SITE_URL="https://scan2dine.example")
    def test_qr_url_uses_site_url(self):
        add_table(self.client_a, 2)
        qr_code = DiningTable.objects.get(number=2).qr_code
        self.assertEqual(qr_code.url, "https://scan2dine.example/restaurant/alpha-cafe/table/2/")

    def test_list_page_suggests_next_number_and_creates_takeaway_qr(self):
        add_table(self.client_a, 3)
        page = self.client_a.get(reverse("restaurants:tables"))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["form"].initial["number"], 4)
        self.assertTrue(QRCode.objects.filter(restaurant=self.alpha, kind="takeaway").exists())
        self.client_a.get(reverse("restaurants:tables"))  # opening twice must not create a second one
        self.assertEqual(QRCode.objects.filter(restaurant=self.alpha, kind="takeaway").count(), 1)

    def test_duplicate_and_out_of_range_numbers_are_rejected(self):
        add_table(self.client_a, 1)
        for bad in (1, 0, 1000):
            response = add_table(self.client_a, bad)
            self.assertEqual(response.status_code, 200)  # form shown again with an error
        self.assertEqual(DiningTable.objects.filter(restaurant=self.alpha).count(), 1)

    def test_two_restaurants_can_both_have_table_1(self):
        client_b = Client()
        register(client_b, "Beta Dhaba", "b@x.com")
        add_table(self.client_a, 1)
        add_table(client_b, 1)
        self.assertEqual(DiningTable.objects.filter(number=1).count(), 2)

    def test_edit_changes_label_and_active_but_never_the_number(self):
        add_table(self.client_a, 7, "Old")
        table = DiningTable.objects.get(number=7)
        url = reverse("restaurants:table_edit", args=[table.pk])
        self.assertNotIn("number", self.client_a.get(url).context["form"].fields)
        self.client_a.post(url, {"label": "New", "number": 99})  # number must be ignored
        table.refresh_from_db()
        self.assertEqual((table.number, table.label, table.is_active), (7, "New", False))

    def test_delete_needs_post_and_removes_table_and_qr(self):
        add_table(self.client_a, 4)
        table = DiningTable.objects.get(number=4)
        url = reverse("restaurants:table_delete", args=[table.pk])
        self.assertEqual(self.client_a.get(url).status_code, 405)
        self.assertTrue(DiningTable.objects.filter(pk=table.pk).exists())
        self.client_a.post(url)
        self.assertFalse(DiningTable.objects.filter(pk=table.pk).exists())
        self.assertFalse(QRCode.objects.filter(restaurant=self.alpha, kind="table").exists())

    def test_anonymous_user_is_sent_to_login(self):
        response = Client().get(reverse("restaurants:tables"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_staff_member_cannot_manage_tables(self):
        staff = User.objects.create_user("staff@x.com", "staff@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="staff@x.com", password=PASSWORD)
        self.assertEqual(client.get(reverse("restaurants:tables")).status_code, 403)
        self.assertEqual(client.get(reverse("restaurants:dashboard")).status_code, 200)


class TableIsolationTests(TestCase):
    """Restaurant B must never touch restaurant A's tables or QR codes."""

    def setUp(self):
        self.a, self.b = Client(), Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Dhaba", "b@x.com")
        add_table(self.a, 1, "AlphaSecretLabel")
        self.table_a = DiningTable.objects.get(restaurant__name="Alpha Cafe", number=1)

    def test_b_cannot_see_a_tables(self):
        page = self.b.get(reverse("restaurants:tables")).content.decode()
        self.assertNotIn("AlphaSecretLabel", page)

    def test_b_cannot_delete_a_table(self):
        response = self.b.post(reverse("restaurants:table_delete", args=[self.table_a.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(DiningTable.objects.filter(pk=self.table_a.pk).exists())

    def test_b_cannot_edit_a_table(self):
        url = reverse("restaurants:table_edit", args=[self.table_a.pk])
        self.assertEqual(self.b.get(url).status_code, 404)
        self.assertEqual(self.b.post(url, {"label": "hacked"}).status_code, 404)
        self.table_a.refresh_from_db()
        self.assertEqual(self.table_a.label, "AlphaSecretLabel")

    def test_b_cannot_download_a_qr_code(self):
        for fmt in ("png", "pdf"):
            url = reverse("restaurants:table_qr", args=[self.table_a.pk, fmt])
            self.assertEqual(self.b.get(url).status_code, 404)
            self.assertEqual(self.a.get(url).status_code, 200)


class QRDownloadTests(TestCase):
    def setUp(self):
        self.client_a = Client()
        register(self.client_a, "Alpha Cafe", "a@x.com")
        add_table(self.client_a, 5)
        self.table = DiningTable.objects.get(number=5)

    def test_table_png_is_a_real_image(self):
        response = self.client_a.get(reverse("restaurants:table_qr", args=[self.table.pk, "png"]))
        self.assertEqual(response["Content-Type"], "image/png")
        image = Image.open(io.BytesIO(response.content))
        self.assertEqual(image.format, "PNG")
        self.assertGreater(image.size[0], 100)

    def test_table_pdf_is_a_real_pdf(self):
        response = self.client_a.get(reverse("restaurants:table_qr", args=[self.table.pk, "pdf"]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_download_flag_sets_attachment_filename(self):
        url = reverse("restaurants:table_qr", args=[self.table.pk, "png"]) + "?download=1"
        header = self.client_a.get(url)["Content-Disposition"]
        self.assertEqual(header, 'attachment; filename="alpha-cafe-table-5.png"')

    @override_settings(ALLOWED_HOSTS=["192.168.0.111"])
    def test_qr_page_uses_the_dashboard_lan_address(self):
        response = self.client_a.get(
            reverse("restaurants:tables"),
            HTTP_HOST="192.168.0.111",
        )
        self.assertContains(response, "http://192.168.0.111/restaurant/alpha-cafe/takeaway/")

    def test_takeaway_png_and_pdf(self):
        png = self.client_a.get(reverse("restaurants:takeaway_qr", args=["png"]))
        pdf = self.client_a.get(reverse("restaurants:takeaway_qr", args=["pdf"]))
        self.assertTrue(png.content.startswith(b"\x89PNG"))
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_unknown_format_is_404(self):
        self.assertEqual(
            self.client_a.get(reverse("restaurants:table_qr", args=[self.table.pk, "exe"])).status_code,
            404,
        )

    def test_hindi_restaurant_name_does_not_crash_the_pdf(self):
        Restaurant.objects.filter(name="Alpha Cafe").update(name="\u0938\u094d\u0935\u093e\u0926 Cafe")
        response = self.client_a.get(reverse("restaurants:table_qr", args=[self.table.pk, "pdf"]))
        self.assertEqual(response.status_code, 200)


class CustomerScanTests(TestCase):
    def setUp(self):
        self.owner = Client()
        register(self.owner, "Alpha Cafe", "a@x.com")
        add_table(self.owner, 5, "Window")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.customer = Client()  # not logged in

    def test_scanning_a_table_qr_opens_the_right_restaurant_and_table(self):
        response = self.customer.get("/restaurant/alpha-cafe/table/5/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alpha Cafe")
        self.assertContains(response, "Table 5")
        self.assertEqual(
            self.customer.session["order_context"],
            {"restaurant_id": self.alpha.id, "mode": "dine_in", "table_number": 5},
        )

    def test_takeaway_qr_opens_takeaway_mode(self):
        response = self.customer.get("/restaurant/alpha-cafe/takeaway/")
        self.assertContains(response, "Takeaway")
        self.assertEqual(self.customer.session["order_context"]["mode"], "takeaway")

    def test_unknown_restaurant_or_table_is_404(self):
        self.assertEqual(self.customer.get("/restaurant/nobody/table/1/").status_code, 404)
        self.assertEqual(self.customer.get("/restaurant/alpha-cafe/table/99/").status_code, 404)

    def test_inactive_table_is_404(self):
        DiningTable.objects.filter(number=5).update(is_active=False)
        self.assertEqual(self.customer.get("/restaurant/alpha-cafe/table/5/").status_code, 404)

    def test_other_restaurants_table_number_does_not_leak(self):
        other = Client()
        register(other, "Beta Dhaba", "b@x.com")
        add_table(other, 8)
        # Beta's table 8 must not be reachable under Alpha's name
        self.assertEqual(self.customer.get("/restaurant/alpha-cafe/table/8/").status_code, 404)

    def test_switched_off_or_expired_restaurant_shows_unavailable_page(self):
        Restaurant.objects.filter(pk=self.alpha.pk).update(is_active=False)
        response = self.customer.get("/restaurant/alpha-cafe/table/5/")
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "not available", status_code=503)
