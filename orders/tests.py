import json
from decimal import Decimal

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from menu.models import MenuCategory, MenuItem
from restaurants.models import DiningTable, Restaurant
from restaurants.test_tables import register

from .models import Order, OrderItem


class OrderBase(TestCase):
    def setUp(self):
        register(Client(), "Alpha Cafe", "a@x.com")
        register(Client(), "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")
        self.cat = MenuCategory.objects.create(restaurant=self.alpha, name="Starters")
        self.tikka = MenuItem.objects.create(restaurant=self.alpha, category=self.cat, name="Tikka", price="180.50")
        self.dal = MenuItem.objects.create(restaurant=self.alpha, category=self.cat, name="Dal", price="220")
        self.sold = MenuItem.objects.create(restaurant=self.alpha, category=self.cat, name="Sold", price="99", is_available=False)
        bcat = MenuCategory.objects.create(restaurant=self.beta, name="Mains")
        self.beta_dish = MenuItem.objects.create(restaurant=self.beta, category=bcat, name="Burger", price="150")
        DiningTable.objects.create(restaurant=self.alpha, number=4)
        self.client = Client()
        self.client.get(reverse("restaurants:customer_table", args=["alpha-cafe", 4]))  # sets the session

    def order(self, items=None, client=None, **extra):
        data = {"items": items if items is not None else [{"id": self.tikka.id, "qty": 2}],
                "name": "Rahul", "phone": "9876543210", "note": ""}
        data.update(extra)
        return (client or self.client).post(
            reverse("orders:place", args=["alpha-cafe"]), json.dumps(data), content_type="application/json")


class PlaceOrderTests(OrderBase):
    def test_order_is_saved_with_server_side_prices(self):
        response = self.order([{"id": self.tikka.id, "qty": 2}, {"id": self.dal.id, "qty": 1}])
        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.total, Decimal("581.00"))  # 2 x 180.50 + 220
        self.assertEqual((order.restaurant, order.table_number, order.mode, order.status),
                         (self.alpha, 4, "dine_in", "new"))
        self.assertEqual(response.json()["url"], reverse("orders:status", args=[order.token]))
        self.assertEqual(OrderItem.objects.filter(order=order).count(), 2)

    def test_browser_cannot_send_its_own_price_or_total(self):
        self.order(items=[{"id": self.tikka.id, "qty": 1, "price": "1"}], total="1", price="1")
        self.assertEqual(Order.objects.get().total, Decimal("180.50"))

    def test_old_orders_keep_their_price_after_menu_change(self):
        self.order()
        self.tikka.price = Decimal("999")
        self.tikka.name = "Renamed"
        self.tikka.save()
        line = OrderItem.objects.get()
        self.assertEqual((line.price, line.name), (Decimal("180.50"), "Tikka"))

    def test_order_numbers_count_up_per_restaurant(self):
        self.order(); self.order()
        self.assertEqual(sorted(Order.objects.values_list("order_number", flat=True)), [1, 2])

    def test_bad_quantities_are_rejected(self):
        for qty in (0, -1, 21, 1.5, "2", True, None):
            self.assertEqual(self.order([{"id": self.tikka.id, "qty": qty}]).status_code, 400, qty)
        self.assertEqual(Order.objects.count(), 0)

    def test_empty_and_malformed_carts_are_rejected(self):
        for items in ([], "x", [1], [{"qty": 1}], [{"id": "7", "qty": 1}]):
            self.assertEqual(self.order(items).status_code, 400)
        bad = self.client.post(reverse("orders:place", args=["alpha-cafe"]), "not json", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

    def test_unavailable_dish_is_refused_and_reported(self):
        response = self.order([{"id": self.sold.id, "qty": 1}])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["remove"], [self.sold.id])

    def test_dish_of_another_restaurant_is_refused(self):
        response = self.order([{"id": self.beta_dish.id, "qty": 1}])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

    def test_hidden_category_dishes_cannot_be_ordered(self):
        self.cat.is_active = False
        self.cat.save()
        self.assertEqual(self.order().status_code, 400)

    def test_name_and_phone_rules(self):
        self.assertEqual(self.order(name="  ").status_code, 400)
        self.assertEqual(self.order(phone="12345").status_code, 400)
        self.assertEqual(self.order(phone="").status_code, 200)
        self.assertEqual(self.order(note="x" * 201).status_code, 400)

    def test_context_must_match_the_restaurant(self):
        other = Client()  # never scanned a QR code
        self.assertEqual(self.order(client=other).status_code, 400)
        other.get(reverse("restaurants:customer_takeaway", args=["beta-cafe"]))
        self.assertEqual(self.order(client=other).status_code, 400)  # scanned Beta, ordering at Alpha

    def test_takeaway_order(self):
        client = Client()
        client.get(reverse("restaurants:customer_takeaway", args=["alpha-cafe"]))
        self.assertEqual(self.order(client=client).status_code, 200)
        order = Order.objects.get()
        self.assertEqual((order.mode, order.table, order.table_number), ("takeaway", None, None))

    def test_switched_off_table_is_refused(self):
        DiningTable.objects.filter(number=4).update(is_active=False)
        self.assertEqual(self.order().status_code, 400)

    def test_too_many_orders_in_a_row_are_slowed_down(self):
        codes = [self.order().status_code for _ in range(7)]
        self.assertEqual(codes, [200] * 5 + [429] * 2)

    def test_expired_restaurant_takes_no_orders(self):
        self.alpha.is_active = False
        self.alpha.save()
        self.assertEqual(self.order().status_code, 503)

    def test_get_is_not_allowed_and_csrf_is_enforced(self):
        self.assertEqual(self.client.get(reverse("orders:place", args=["alpha-cafe"])).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        response = strict.post(reverse("orders:place", args=["alpha-cafe"]), "{}", content_type="application/json")
        self.assertEqual(response.status_code, 403)

    def test_deleting_a_table_keeps_the_order(self):
        self.order()
        DiningTable.objects.get(number=4).delete()
        order = Order.objects.get()
        self.assertIsNone(order.table)
        self.assertEqual(order.table_number, 4)

    def test_deleting_a_dish_keeps_the_order_line(self):
        self.order()
        self.tikka.delete()
        self.assertEqual(OrderItem.objects.get().name, "Tikka")


class StatusPageTests(OrderBase):
    def test_status_page_by_token(self):
        self.order()
        order = Order.objects.get()
        page = self.client.get(reverse("orders:status", args=[order.token]))
        self.assertContains(page, "Order #1")
        self.assertContains(page, "&#8377;361")
        self.assertContains(page, 'http-equiv="refresh"')

    def test_finished_order_stops_refreshing(self):
        self.order()
        Order.objects.update(status="completed")
        page = self.client.get(reverse("orders:status", args=[Order.objects.get().token]))
        self.assertNotContains(page, 'http-equiv="refresh"')

    def test_unknown_token_is_404(self):
        self.assertEqual(Client().get("/order/00000000-0000-0000-0000-000000000000/").status_code, 404)

    def test_guessing_order_numbers_shows_nothing(self):
        self.assertEqual(Client().get("/order/1/").status_code, 404)


class MenuPageCartTests(OrderBase):
    def test_menu_has_add_controls_only_for_available_dishes(self):
        page = self.client.get(reverse("restaurants:customer_table", args=["alpha-cafe", 4]))
        self.assertContains(page, '<div class="mt-2" data-controls></div>', count=2)  # Tikka and Dal, not the sold-out dish
        self.assertContains(page, 'data-price="180.50"')
        self.assertContains(page, "Place order")

    def test_menu_query_count_stays_flat(self):
        url = reverse("restaurants:customer_table", args=["alpha-cafe", 4])
        self.client.get(url)
        with CaptureQueriesContext(connection) as few:
            self.client.get(url)
        for i in range(10):
            MenuItem.objects.create(restaurant=self.alpha, category=self.cat, name=f"X{i}", price=10)
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertEqual(len(few), len(many))
