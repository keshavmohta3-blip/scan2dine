from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from restaurants.models import Restaurant, RestaurantUser
from restaurants.stats import dashboard_stats
from restaurants.test_tables import PASSWORD, register

from .models import Order, OrderItem

User = get_user_model()


def make_order(restaurant, number=1, status="new", total="100", name="Dal", **extra):
    order = Order.objects.create(restaurant=restaurant, order_number=number, mode="takeaway",
                                 status=status, customer_name="Rahul", total=Decimal(total), **extra)
    OrderItem.objects.create(order=order, name=name, food_type="veg", price=Decimal(total), quantity=1)
    return order


class RestaurantOrderBase(TestCase):
    def setUp(self):
        self.a, self.b = Client(), Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")

    def move(self, order, to, client=None, back="orders"):
        return (client or self.a).post(reverse("orders:set_status", args=[order.pk]), {"to": to, "back": back})


class StatusFlowTests(RestaurantOrderBase):
    def test_order_walks_through_every_step(self):
        order = make_order(self.alpha)
        for step in ("accepted", "preparing", "ready", "completed"):
            self.move(order, step)
            order.refresh_from_db()
            self.assertEqual(order.status, step)

    def test_steps_cannot_be_skipped_or_reversed(self):
        order = make_order(self.alpha)
        self.move(order, "completed")
        order.refresh_from_db()
        self.assertEqual(order.status, "new")
        order.status = "preparing"
        order.save()
        self.move(order, "new")
        self.move(order, "accepted")
        order.refresh_from_db()
        self.assertEqual(order.status, "preparing")

    def test_unknown_status_is_ignored(self):
        order = make_order(self.alpha)
        self.move(order, "banana")
        self.move(order, "")
        order.refresh_from_db()
        self.assertEqual(order.status, "new")

    def test_double_click_does_not_jump_two_steps(self):
        order = make_order(self.alpha)
        self.move(order, "accepted")
        self.move(order, "accepted")  # second click on a stale page
        order.refresh_from_db()
        self.assertEqual(order.status, "accepted")

    def test_cancel_works_until_finished(self):
        for status in ("new", "accepted", "preparing", "ready"):
            order = make_order(self.alpha, number=Order.objects.count() + 1, status=status)
            self.move(order, "cancelled")
            order.refresh_from_db()
            self.assertEqual(order.status, "cancelled", status)

    def test_finished_orders_are_locked(self):
        for status in ("completed", "cancelled"):
            order = make_order(self.alpha, number=Order.objects.count() + 1, status=status)
            for to in ("new", "accepted", "cancelled", "completed"):
                self.move(order, to)
            order.refresh_from_db()
            self.assertEqual(order.status, status)

    def test_status_change_needs_post(self):
        order = make_order(self.alpha)
        self.assertEqual(self.a.get(reverse("orders:set_status", args=[order.pk])).status_code, 405)

    def test_customer_page_shows_the_new_status(self):
        order = make_order(self.alpha)
        self.move(order, "accepted")
        page = Client().get(reverse("orders:status", args=[order.token]))
        self.assertContains(page, "The restaurant accepted your order.")

    def test_redirects_back_to_kitchen_or_orders(self):
        order = make_order(self.alpha)
        self.assertRedirects(self.move(order, "accepted", back="kitchen"), reverse("orders:kitchen"))
        self.assertRedirects(self.move(order, "preparing", back="https://evil.example"), reverse("orders:list"))


class IsolationAndAccessTests(RestaurantOrderBase):
    def test_other_restaurant_cannot_change_my_order(self):
        order = make_order(self.alpha)
        self.assertEqual(self.move(order, "accepted", client=self.b).status_code, 404)
        self.assertEqual(self.move(order, "cancelled", client=self.b).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.status, "new")

    def test_lists_show_only_my_orders(self):
        make_order(self.alpha, name="Alpha Special")
        make_order(self.beta, name="Beta Secret")
        for name in ("orders:list", "orders:kitchen"):
            page = self.a.get(reverse(name))
            self.assertContains(page, "Alpha Special")
            self.assertNotContains(page, "Beta Secret")

    def test_anonymous_is_sent_to_login(self):
        for name in ("orders:list", "orders:kitchen"):
            response = Client().get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertIn("login", response.url)

    def test_staff_can_use_orders_and_kitchen(self):
        staff = User.objects.create_user("s@x.com", "s@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="s@x.com", password=PASSWORD)
        order = make_order(self.alpha)
        self.assertEqual(client.get(reverse("orders:list")).status_code, 200)
        self.assertEqual(client.get(reverse("orders:kitchen")).status_code, 200)
        self.move(order, "accepted", client=client)
        order.refresh_from_db()
        self.assertEqual(order.status, "accepted")

    def test_expired_restaurant_is_blocked(self):
        self.alpha.is_active = False
        self.alpha.save()
        self.assertEqual(self.a.get(reverse("orders:list")).status_code, 403)


class ListAndKitchenTests(RestaurantOrderBase):
    def test_kitchen_shows_only_orders_to_cook_oldest_first(self):
        make_order(self.alpha, 1, "new", name="First")
        make_order(self.alpha, 2, "preparing", name="Second")
        make_order(self.alpha, 3, "ready", name="AlreadyReady")
        make_order(self.alpha, 4, "completed", name="Done")
        page = self.a.get(reverse("orders:kitchen"))
        self.assertEqual([o.order_number for o in page.context["orders"]], [1, 2])
        self.assertNotContains(page, "AlreadyReady")

    def test_orders_page_splits_open_and_finished(self):
        make_order(self.alpha, 1, "ready")
        make_order(self.alpha, 2, "completed")
        make_order(self.alpha, 3, "cancelled")
        page = self.a.get(reverse("orders:list"))
        self.assertEqual([o.order_number for o in page.context["active"]], [1])
        self.assertEqual(len(page.context["finished"]), 2)

    def test_empty_states(self):
        self.assertContains(self.a.get(reverse("orders:list")), "No open orders")
        self.assertContains(self.a.get(reverse("orders:kitchen")), "Nothing to cook")

    def test_query_count_stays_flat(self):
        make_order(self.alpha, 1)
        self.a.get(reverse("orders:list"))
        with CaptureQueriesContext(connection) as few:
            self.a.get(reverse("orders:list"))
        for n in range(2, 12):
            make_order(self.alpha, n)
        with CaptureQueriesContext(connection) as many:
            self.a.get(reverse("orders:list"))
        self.assertEqual(len(few), len(many))


class DashboardNumbersTests(RestaurantOrderBase):
    def test_orders_and_sales_today_skip_cancelled_and_other_days(self):
        make_order(self.alpha, 1, "new", total="200")
        make_order(self.alpha, 2, "completed", total="150.50")
        make_order(self.alpha, 3, "cancelled", total="999")
        old = make_order(self.alpha, 4, "completed", total="500")
        Order.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
        make_order(self.beta, 1, "new", total="777")
        stats = dashboard_stats(self.alpha)
        self.assertEqual((stats["orders_today"], stats["sales_today"], stats["new_orders"]),
                         (2, Decimal("350.50"), 1))

    def test_empty_day_shows_zero(self):
        stats = dashboard_stats(self.alpha)
        self.assertEqual((stats["orders_today"], stats["sales_today"]), (0, 0))

    def test_dashboard_page_shows_new_order_alert_and_links(self):
        make_order(self.alpha, 1, "new", total="200")
        page = self.a.get(reverse("restaurants:dashboard"))
        self.assertContains(page, "1 new order")
        self.assertContains(page, "&#8377;200")
        self.assertContains(page, reverse("orders:kitchen"))

    def test_dashboard_query_count_stays_flat(self):
        self.a.get(reverse("restaurants:dashboard"))
        with CaptureQueriesContext(connection) as few:
            self.a.get(reverse("restaurants:dashboard"))
        for n in range(1, 8):
            make_order(self.alpha, n)
        with CaptureQueriesContext(connection) as many:
            self.a.get(reverse("restaurants:dashboard"))
        self.assertEqual(len(few), len(many))


class BeepSwitchTests(RestaurantOrderBase):
    def test_pages_show_new_order_count_for_sound(self):
        make_order(self.alpha)
        make_order(self.alpha, number=2, status="preparing")
        for name in ("orders:kitchen", "orders:list"):
            r = self.a.get(reverse(name))
            self.assertContains(r, "beepSwitch")
            self.assertContains(r, "var count = 1;")  # only the NEW order counts
