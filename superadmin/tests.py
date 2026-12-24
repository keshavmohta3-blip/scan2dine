from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from orders.test_restaurant import make_order
from restaurants.models import Restaurant, Subscription
from restaurants.test_tables import PASSWORD, register

from .models import SubscriptionPayment

User = get_user_model()


class PlatformBase(TestCase):
    def setUp(self):
        self.owner_a, self.owner_b = Client(), Client()
        register(self.owner_a, "Alpha Cafe", "a@x.com")
        register(self.owner_b, "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")
        User.objects.create_superuser("boss@x.com", "boss@x.com", PASSWORD)
        self.boss = Client()
        self.boss.login(username="boss@x.com", password=PASSWORD)

    def sub(self, restaurant, **fields):
        Subscription.objects.filter(restaurant=restaurant).update(**fields)
        return Subscription.objects.get(restaurant=restaurant)

    def pay(self, restaurant, **data):
        body = {"amount": "999", "days": "30", "note": ""}
        body.update(data)
        return self.boss.post(reverse("superadmin:payment", args=[restaurant.pk]), body)


class AccessTests(PlatformBase):
    URLS = ["superadmin:overview", "superadmin:restaurants"]

    def test_anonymous_goes_to_login(self):
        for name in self.URLS:
            response = Client().get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertIn("login", response.url)

    def test_restaurant_owner_gets_not_found(self):
        for name in self.URLS:
            self.assertEqual(self.owner_a.get(reverse(name)).status_code, 404)
        self.assertEqual(self.owner_a.get(reverse("superadmin:detail", args=[self.beta.pk])).status_code, 404)

    def test_owner_cannot_use_any_action(self):
        for name, extra in (("payment", {"amount": "1", "days": "1"}), ("free_days", {"days": "5"}), ("toggle", {})):
            response = self.owner_a.post(reverse(f"superadmin:{name}", args=[self.alpha.pk]), extra)
            self.assertEqual(response.status_code, 404, name)
        self.assertFalse(SubscriptionPayment.objects.exists())
        self.alpha.refresh_from_db()
        self.assertTrue(self.alpha.is_active)

    def test_staff_flag_alone_is_not_enough(self):
        User.objects.create_user("st@x.com", "st@x.com", PASSWORD, is_staff=True)
        client = Client()
        client.login(username="st@x.com", password=PASSWORD)
        self.assertEqual(client.get(reverse("superadmin:overview")).status_code, 404)

    def test_superuser_without_restaurant_lands_on_the_platform(self):
        self.assertRedirects(self.boss.get(reverse("restaurants:dashboard")), reverse("superadmin:overview"))

    def test_actions_need_post(self):
        for name in ("payment", "free_days", "toggle"):
            self.assertEqual(self.boss.get(reverse(f"superadmin:{name}", args=[self.alpha.pk])).status_code, 405)


class OverviewTests(PlatformBase):
    def test_counts(self):
        today = timezone.localdate()
        self.sub(self.alpha, status="active", plan="monthly", end_date=today + timedelta(days=10))
        gamma = Restaurant.objects.create(name="Old", address="x", phone="9876543210")
        Subscription.objects.create(restaurant=gamma, status="trial", start_date=today - timedelta(days=20),
                                    end_date=today - timedelta(days=6))
        page = self.boss.get(reverse("superadmin:overview"))
        c = page.context["counts"]
        self.assertEqual((c["total"], c["paying"], c["trials"], c["expired"], c["suspended"]), (3, 1, 1, 1, 0))

    def test_suspended_is_counted_once(self):
        Restaurant.objects.filter(pk=self.alpha.pk).update(is_active=False)
        c = self.boss.get(reverse("superadmin:overview")).context["counts"]
        self.assertEqual((c["suspended"], c["trials"], c["expired"]), (1, 1, 0))

    def test_money_and_orders(self):
        self.pay(self.alpha, amount="500")
        self.pay(self.beta, amount="250.50")
        old = SubscriptionPayment.objects.filter(restaurant=self.beta).first()
        SubscriptionPayment.objects.filter(pk=old.pk).update(paid_on=timezone.localdate() - timedelta(days=60))
        make_order(self.alpha, 1, total="200")
        make_order(self.beta, 1, total="100")
        make_order(self.beta, 2, total="999", status="cancelled")
        ctx = self.boss.get(reverse("superadmin:overview")).context
        self.assertEqual((ctx["revenue_month"], ctx["revenue_total"]), (Decimal("500"), Decimal("750.50")))
        self.assertEqual((ctx["orders_today"], ctx["sales_today"]), (2, Decimal("300")))

    def test_ending_soon_list(self):
        today = timezone.localdate()
        self.sub(self.alpha, end_date=today + timedelta(days=2))
        self.sub(self.beta, end_date=today + timedelta(days=9))
        names = [r.name for r in self.boss.get(reverse("superadmin:overview")).context["soon"]]
        self.assertEqual(names, ["Alpha Cafe"])


class ListTests(PlatformBase):
    def test_search_and_filters(self):
        url = reverse("superadmin:restaurants")
        today = timezone.localdate()
        self.sub(self.beta, status="active", plan="monthly", end_date=today + timedelta(days=20))
        names = lambda **q: sorted(r.name for r in self.boss.get(url, q).context["page"])
        self.assertEqual(names(q="alpha"), ["Alpha Cafe"])
        self.assertEqual(names(q="b@x.com"), ["Beta Cafe"])
        self.assertEqual(names(state="trial"), ["Alpha Cafe"])
        self.assertEqual(names(state="active"), ["Beta Cafe"])
        self.assertEqual(names(state="expired"), [])
        Restaurant.objects.filter(pk=self.alpha.pk).update(is_active=False)
        self.assertEqual(names(state="suspended"), ["Alpha Cafe"])

    def test_row_shows_owner_and_order_count(self):
        make_order(self.alpha, 1)
        make_order(self.alpha, 2)
        page = self.boss.get(reverse("superadmin:restaurants"))
        self.assertContains(page, "a@x.com")
        self.assertContains(page, "2 orders")

    def test_query_count_stays_flat(self):
        url = reverse("superadmin:restaurants")
        self.boss.get(url)
        with CaptureQueriesContext(connection) as few:
            self.boss.get(url)
        for n in range(8):
            r = Restaurant.objects.create(name=f"R{n}", address="x", phone="9876543210")
            Subscription.start_trial(r)
            make_order(r, 1)
        with CaptureQueriesContext(connection) as many:
            self.boss.get(url)
        self.assertEqual(len(few), len(many))


class PaymentTests(PlatformBase):
    def test_payment_extends_from_the_current_end_date_and_activates(self):
        today = timezone.localdate()
        self.sub(self.alpha, end_date=today + timedelta(days=5))
        self.pay(self.alpha, days="30")
        sub = Subscription.objects.get(restaurant=self.alpha)
        self.assertEqual((sub.status, sub.plan, sub.end_date), ("active", "monthly", today + timedelta(days=35)))
        row = SubscriptionPayment.objects.get()
        self.assertEqual((row.restaurant, row.amount, row.days_added), (self.alpha, Decimal("999.00"), 30))
        self.assertEqual(row.recorded_by.email, "boss@x.com")

    def test_payment_after_expiry_counts_from_today(self):
        today = timezone.localdate()
        self.sub(self.alpha, status="expired", start_date=today - timedelta(days=60), end_date=today - timedelta(days=30))
        self.pay(self.alpha, days="30")
        self.assertEqual(Subscription.objects.get(restaurant=self.alpha).end_date, today + timedelta(days=30))

    def test_paid_restaurant_can_work_again(self):
        today = timezone.localdate()
        self.sub(self.alpha, status="expired", start_date=today - timedelta(days=60), end_date=today - timedelta(days=30))
        self.assertEqual(self.owner_a.get(reverse("restaurants:dashboard")).status_code, 403)
        self.pay(self.alpha)
        self.assertEqual(self.owner_a.get(reverse("restaurants:dashboard")).status_code, 200)

    def test_bad_input_changes_nothing(self):
        before = Subscription.objects.get(restaurant=self.alpha).end_date
        for bad in ({"amount": "0"}, {"amount": "-5"}, {"amount": "abc"}, {"amount": "100000"},
                    {"days": "0"}, {"days": "367"}, {"days": "x"}, {"days": ""}):
            self.pay(self.alpha, **bad)
        self.assertFalse(SubscriptionPayment.objects.exists())
        self.assertEqual(Subscription.objects.get(restaurant=self.alpha).end_date, before)

    def test_payment_goes_only_to_the_chosen_restaurant(self):
        before = Subscription.objects.get(restaurant=self.beta).end_date
        self.pay(self.alpha)
        self.assertEqual(Subscription.objects.get(restaurant=self.beta).end_date, before)

    def test_unknown_restaurant_is_404(self):
        self.assertEqual(self.boss.post(reverse("superadmin:payment", args=[99999]), {"amount": "1", "days": "1"}).status_code, 404)


class FreeDaysAndSuspendTests(PlatformBase):
    def test_free_days_extend_and_revive_expired_trial(self):
        today = timezone.localdate()
        self.sub(self.alpha, status="expired", start_date=today - timedelta(days=30), end_date=today - timedelta(days=10))
        self.boss.post(reverse("superadmin:free_days", args=[self.alpha.pk]), {"days": "7"})
        sub = Subscription.objects.get(restaurant=self.alpha)
        self.assertEqual((sub.status, sub.end_date), ("trial", today + timedelta(days=7)))
        self.assertFalse(SubscriptionPayment.objects.exists())

    def test_free_days_limits(self):
        before = Subscription.objects.get(restaurant=self.alpha).end_date
        for bad in ("0", "91", "x", ""):
            self.boss.post(reverse("superadmin:free_days", args=[self.alpha.pk]), {"days": bad})
        self.assertEqual(Subscription.objects.get(restaurant=self.alpha).end_date, before)

    def test_suspend_blocks_everyone_and_activate_restores(self):
        from django.test import Client as C
        from menu.models import MenuCategory, MenuItem
        cat = MenuCategory.objects.create(restaurant=self.alpha, name="S")
        MenuItem.objects.create(restaurant=self.alpha, category=cat, name="Hidden", price=10)
        from restaurants.models import DiningTable
        DiningTable.objects.create(restaurant=self.alpha, number=1)
        menu = reverse("restaurants:customer_table", args=["alpha-cafe", 1])
        self.assertEqual(C().get(menu).status_code, 200)
        self.boss.post(reverse("superadmin:toggle", args=[self.alpha.pk]))
        self.assertEqual(self.owner_a.get(reverse("restaurants:dashboard")).status_code, 403)
        page = C().get(menu)
        self.assertEqual(page.status_code, 503)
        self.assertNotContains(page, "Hidden", status_code=503)
        self.boss.post(reverse("superadmin:toggle", args=[self.alpha.pk]))
        self.assertEqual(self.owner_a.get(reverse("restaurants:dashboard")).status_code, 200)

    def test_detail_page(self):
        self.pay(self.alpha, amount="750", note="UPI ref 123")
        page = self.boss.get(reverse("superadmin:detail", args=[self.alpha.pk]))
        self.assertContains(page, "UPI ref 123")
        self.assertContains(page, "a@x.com")
        self.assertContains(page, "wa.me/919876543210")
