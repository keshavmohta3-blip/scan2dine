from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from menu.models import MenuCategory, MenuItem

from .models import DiningTable, Restaurant, RestaurantUser
from .stats import dashboard_stats
from .test_tables import PASSWORD, register

User = get_user_model()


class DashboardTests(TestCase):
    def setUp(self):
        self.a, self.b = Client(), Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")

    def add_menu(self, restaurant, available=2, sold_out=1):
        cat = MenuCategory.objects.create(restaurant=restaurant, name="Starters")
        for i in range(available + sold_out):
            MenuItem.objects.create(restaurant=restaurant, category=cat, name=f"D{i}", price=100,
                                    is_available=i < available)

    def test_new_restaurant_sees_checklist_with_nothing_done(self):
        stats = dashboard_stats(self.alpha)
        self.assertEqual([done for _, done, _ in stats["steps"]], [False, False, False])
        self.assertContains(self.a.get(reverse("restaurants:dashboard")), "Get started")

    def test_counts_and_checklist_follow_the_data(self):
        self.add_menu(self.alpha)
        DiningTable.objects.create(restaurant=self.alpha, number=1)
        stats = dashboard_stats(self.alpha)
        self.assertEqual((stats["dishes"], stats["available"], stats["sold_out"], stats["tables"],
                          stats["categories"]), (3, 2, 1, 1, 1))
        page = self.a.get(reverse("restaurants:dashboard"))
        self.assertNotContains(page, "Get started")  # all three steps are done
        self.assertContains(page, "1 sold out")

    def test_counts_never_include_another_restaurant(self):
        self.add_menu(self.beta, available=5, sold_out=0)
        DiningTable.objects.create(restaurant=self.beta, number=1)
        stats = dashboard_stats(self.alpha)
        self.assertEqual((stats["dishes"], stats["tables"], stats["categories"]), (0, 0, 0))

    def test_staff_does_not_see_the_checklist(self):
        staff = User.objects.create_user("s@x.com", "s@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="s@x.com", password=PASSWORD)
        page = client.get(reverse("restaurants:dashboard"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Get started")
        self.assertNotContains(page, "Tables and QR codes")

    def test_query_count_stays_the_same_with_more_data(self):
        self.a.get(reverse("restaurants:dashboard"))
        with CaptureQueriesContext(connection) as few:
            self.a.get(reverse("restaurants:dashboard"))
        self.add_menu(self.alpha, 10, 5)
        for n in range(1, 6):
            DiningTable.objects.create(restaurant=self.alpha, number=n)
        with CaptureQueriesContext(connection) as many:
            self.a.get(reverse("restaurants:dashboard"))
        self.assertEqual(len(few), len(many))
