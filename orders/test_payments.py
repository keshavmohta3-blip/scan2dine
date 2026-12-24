import json
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from menu.models import MenuCategory, MenuItem
from restaurants.models import Restaurant, RestaurantUser
from restaurants.stats import dashboard_stats
from restaurants.test_tables import PASSWORD, register

from .models import Order, PaymentSettings
from .payments import upi_link
from .test_restaurant import make_order

User = get_user_model()


class PaymentBase(TestCase):
    def setUp(self):
        self.a, self.b = Client(), Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")
        cat = MenuCategory.objects.create(restaurant=self.alpha, name="Starters")
        self.dish = MenuItem.objects.create(restaurant=self.alpha, category=cat, name="Tikka", price="180.50")
        self.customer = Client()
        self.customer.get(reverse("restaurants:customer_takeaway", args=["alpha-cafe"]))

    def place(self, **extra):
        data = {"items": [{"id": self.dish.id, "qty": 2}], "name": "Rahul", "phone": "", "note": ""}
        data.update(extra)
        return self.customer.post(reverse("orders:place", args=["alpha-cafe"]), json.dumps(data),
                                  content_type="application/json")

    def set_upi(self, restaurant=None, upi="alpha@okbank"):
        PaymentSettings.objects.update_or_create(restaurant=restaurant or self.alpha, defaults={"upi_id": upi})


class PlaceWithPaymentTests(PaymentBase):
    def test_default_is_cash_and_unpaid(self):
        self.assertEqual(self.place().status_code, 200)
        order = Order.objects.get()
        self.assertEqual((order.payment_method, order.payment_status, order.paid_at), ("cash", "unpaid", None))

    def test_upi_needs_the_restaurant_to_have_an_upi_id(self):
        self.assertEqual(self.place(payment_method="upi").status_code, 400)
        self.set_upi()
        self.assertEqual(self.place(payment_method="upi").status_code, 200)
        self.assertEqual(Order.objects.get().payment_method, "upi")

    def test_switching_upi_off_blocks_new_upi_orders(self):
        self.set_upi(upi="")
        self.assertEqual(self.place(payment_method="upi").status_code, 400)

    def test_unknown_methods_are_rejected(self):
        for bad in ("card", "UPI", 5, ["upi"]):
            self.assertEqual(self.place(payment_method=bad).status_code, 400, bad)

    def test_customer_cannot_send_a_paid_flag(self):
        self.place(payment_status="paid", paid_at="2020-01-01")
        self.assertEqual(Order.objects.get().payment_status, "unpaid")

    def test_menu_shows_upi_choice_only_when_enabled(self):
        url = reverse("restaurants:customer_takeaway", args=["alpha-cafe"])
        self.assertNotContains(self.client.get(url), 'id="pay-upi"')
        self.set_upi()
        self.assertContains(self.client.get(url), 'id="pay-upi"')
        self.assertContains(self.client.get(url), 'id="pay-cash"')


class UpiLinkAndStatusPageTests(PaymentBase):
    def test_link_has_the_right_amount_and_account(self):
        self.set_upi()
        self.place(payment_method="upi")
        order = Order.objects.get()
        parsed = urlparse(upi_link(order, "alpha@okbank"))
        query = parse_qs(parsed.query)
        self.assertEqual((parsed.scheme, parsed.netloc), ("upi", "pay"))
        self.assertEqual(query["pa"], ["alpha@okbank"])
        self.assertEqual(query["am"], ["361.00"])  # 2 x 180.50, from the database
        self.assertEqual((query["cu"], query["pn"], query["tn"]), (["INR"], ["Alpha Cafe"], ["Order 1"]))

    def test_special_characters_in_the_name_cannot_break_the_link(self):
        self.alpha.name = "A&B Cafe #1"
        self.alpha.save()
        self.set_upi()
        self.place(payment_method="upi")
        query = parse_qs(urlparse(upi_link(Order.objects.get(), "alpha@okbank")).query)
        self.assertEqual(query["pn"], ["A&B Cafe #1"])
        self.assertEqual(len(query["am"]), 1)

    def test_status_page_shows_pay_button_until_paid_or_cancelled(self):
        self.set_upi()
        self.place(payment_method="upi")
        order = Order.objects.get()
        url = reverse("orders:status", args=[order.token])
        self.assertContains(self.client.get(url), "Open my UPI app")
        self.assertContains(self.client.get(url), "alpha@okbank")
        Order.objects.filter(pk=order.pk).update(payment_status="paid", paid_at=timezone.now())
        page = self.client.get(url)
        self.assertNotContains(page, "Open my UPI app")
        self.assertContains(page, "Paid by UPI")
        Order.objects.filter(pk=order.pk).update(payment_status="unpaid", paid_at=None, status="cancelled")
        self.assertNotContains(self.client.get(url), "Open my UPI app")

    def test_cash_order_has_no_upi_button(self):
        self.set_upi()
        self.place()
        page = self.client.get(reverse("orders:status", args=[Order.objects.get().token]))
        self.assertNotContains(page, "Open my UPI app")
        self.assertContains(page, "pay cash at the counter")


class MarkPaidTests(PaymentBase):
    def paid(self, order, client=None):
        return (client or self.a).post(reverse("orders:mark_paid", args=[order.pk]), {"back": "orders"})

    def test_restaurant_marks_an_order_paid(self):
        order = make_order(self.alpha)
        self.paid(order)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")
        self.assertIsNotNone(order.paid_at)

    def test_second_click_keeps_the_first_paid_time(self):
        order = make_order(self.alpha)
        self.paid(order)
        order.refresh_from_db()
        first = order.paid_at
        self.paid(order)
        order.refresh_from_db()
        self.assertEqual(order.paid_at, first)

    def test_cancelled_order_cannot_be_marked_paid(self):
        order = make_order(self.alpha, status="cancelled")
        self.paid(order)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "unpaid")

    def test_other_restaurant_cannot_mark_my_order(self):
        order = make_order(self.alpha)
        self.assertEqual(self.paid(order, client=self.b).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "unpaid")

    def test_customer_and_anonymous_cannot_mark_paid(self):
        order = make_order(self.alpha)
        response = self.paid(order, client=Client())
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "unpaid")

    def test_staff_can_mark_paid_and_needs_post(self):
        staff = User.objects.create_user("s@x.com", "s@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="s@x.com", password=PASSWORD)
        order = make_order(self.alpha)
        self.paid(order, client=client)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")
        self.assertEqual(client.get(reverse("orders:mark_paid", args=[order.pk])).status_code, 405)

    def test_cards_show_payment_state_and_button(self):
        make_order(self.alpha, 1)
        second = make_order(self.alpha, 2)
        Order.objects.filter(pk=second.pk).update(payment_status="paid", paid_at=timezone.now())
        page = self.a.get(reverse("orders:list"))
        self.assertContains(page, "Mark paid", count=1)  # only the unpaid one
        self.assertContains(page, "Cash &middot; Paid")

    def test_database_refuses_paid_without_time(self):
        order = make_order(self.alpha)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.filter(pk=order.pk).update(payment_status="paid")


class PaymentSettingsTests(PaymentBase):
    url = property(lambda self: reverse("orders:payment_settings"))

    def test_owner_saves_a_upi_id(self):
        self.a.post(self.url, {"upi_id": " alpha@okbank "})
        self.assertEqual(PaymentSettings.objects.get(restaurant=self.alpha).upi_id, "alpha@okbank")

    def test_owner_can_switch_upi_off(self):
        self.set_upi()
        self.a.post(self.url, {"upi_id": ""})
        self.assertEqual(PaymentSettings.objects.get(restaurant=self.alpha).upi_id, "")

    def test_bad_ids_are_rejected(self):
        for bad in ("alpha", "@bank", "a b@bank", "alpha@", "alpha@bank.com", "x" * 90 + "@bank"):
            self.a.post(self.url, {"upi_id": bad})
        self.assertFalse(PaymentSettings.objects.filter(upi_id__gt="").exists())

    def test_each_restaurant_has_its_own_settings(self):
        self.a.post(self.url, {"upi_id": "alpha@okbank"})
        self.b.post(self.url, {"upi_id": "beta@okbank"})
        self.assertEqual(PaymentSettings.objects.get(restaurant=self.alpha).upi_id, "alpha@okbank")
        self.assertEqual(PaymentSettings.objects.get(restaurant=self.beta).upi_id, "beta@okbank")
        self.assertNotContains(self.a.get(self.url), "beta@okbank")

    def test_browser_cannot_choose_the_restaurant(self):
        self.b.post(self.url, {"upi_id": "beta@okbank", "restaurant": self.alpha.pk})
        self.assertFalse(PaymentSettings.objects.filter(restaurant=self.alpha).exists())

    def test_staff_and_anonymous_are_blocked(self):
        staff = User.objects.create_user("s@x.com", "s@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="s@x.com", password=PASSWORD)
        self.assertEqual(client.get(self.url).status_code, 403)
        self.assertEqual(Client().get(self.url).status_code, 302)


class DashboardUnpaidTests(PaymentBase):
    def test_unpaid_amount_counts_only_open_money_of_today(self):
        make_order(self.alpha, 1, total="200")
        paid = make_order(self.alpha, 2, total="150")
        Order.objects.filter(pk=paid.pk).update(payment_status="paid", paid_at=timezone.now())
        make_order(self.alpha, 3, status="cancelled", total="999")
        make_order(self.beta, 1, total="777")
        stats = dashboard_stats(self.alpha)
        self.assertEqual((stats["sales_today"], stats["unpaid_today"]), (Decimal("350"), Decimal("200")))
        page = self.a.get(reverse("restaurants:dashboard"))
        self.assertContains(page, "200 not paid yet")

    def test_all_paid_message(self):
        self.assertContains(self.a.get(reverse("restaurants:dashboard")), "All paid")
