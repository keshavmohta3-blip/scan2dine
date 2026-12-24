from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Restaurant, RestaurantUser, Subscription

User = get_user_model()
PASSWORD = "Str0ng-Pass-123"


def register(client, name, email):
    return client.post(
        reverse("restaurants:register"),
        {
            "restaurant_name": name,
            "phone": "9876543210",
            "address": "12 Main Road",
            "city": "Delhi",
            "owner_name": "Owner",
            "email": email,
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )


class RegistrationTests(TestCase):
    def test_registration_creates_everything(self):
        response = register(self.client, "Food Corner", "Owner@Food.com")
        self.assertRedirects(response, reverse("restaurants:dashboard"))

        user = User.objects.get(email="owner@food.com")  # email saved in lower case
        restaurant = Restaurant.objects.get(name="Food Corner")
        self.assertEqual(restaurant.slug, "food-corner")
        self.assertEqual(user.membership.restaurant, restaurant)
        self.assertEqual(user.membership.role, RestaurantUser.Role.OWNER)
        self.assertEqual(restaurant.subscription.status, Subscription.Status.TRIAL)
        self.assertTrue(restaurant.subscription.is_valid)
        self.assertEqual(restaurant.subscription.days_left, 14)

    def test_same_name_gets_a_different_slug(self):
        register(Client(), "Food Corner", "a@x.com")
        register(Client(), "Food Corner", "b@x.com")
        slugs = set(Restaurant.objects.values_list("slug", flat=True))
        self.assertEqual(slugs, {"food-corner", "food-corner-2"})

    def test_duplicate_email_is_rejected(self):
        register(Client(), "One", "same@x.com")
        response = register(Client(), "Two", "SAME@x.com")
        self.assertEqual(response.status_code, 200)  # form shown again with an error
        self.assertEqual(Restaurant.objects.count(), 1)

    def test_bad_phone_is_rejected(self):
        response = self.client.post(
            reverse("restaurants:register"),
            {
                "restaurant_name": "X", "phone": "12345", "address": "a", "city": "Delhi",
                "owner_name": "O", "email": "x@x.com", "password1": PASSWORD, "password2": PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Restaurant.objects.count(), 0)

    def test_login_with_email_in_any_case(self):
        register(Client(), "Food Corner", "owner@food.com")
        ok = self.client.login(username="owner@food.com", password=PASSWORD)
        self.assertTrue(ok)
        response = self.client.post(
            reverse("accounts:login"), {"username": "OWNER@Food.com", "password": PASSWORD}
        )
        self.assertRedirects(response, reverse("restaurants:dashboard"))


class IsolationTests(TestCase):
    """The most important tests: one restaurant must never reach another's data."""

    def setUp(self):
        self.a, self.b = Client(), Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Dhaba", "b@x.com")

    def test_each_owner_sees_only_their_own_restaurant(self):
        page_a = self.a.get(reverse("restaurants:dashboard")).content.decode()
        page_b = self.b.get(reverse("restaurants:dashboard")).content.decode()
        self.assertIn("Alpha Cafe", page_a)
        self.assertNotIn("Beta Dhaba", page_a)
        self.assertIn("Beta Dhaba", page_b)
        self.assertNotIn("Alpha Cafe", page_b)

    def test_for_restaurant_filters_rows(self):
        a = Restaurant.objects.get(name="Alpha Cafe")
        b = Restaurant.objects.get(name="Beta Dhaba")
        self.assertEqual(list(Subscription.objects.filter(restaurant=a)), [a.subscription])
        self.assertNotIn(b.subscription, Subscription.objects.filter(restaurant=a))

    def test_anonymous_user_is_sent_to_login(self):
        response = Client().get(reverse("restaurants:dashboard"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={reverse('restaurants:dashboard')}"
        )

    def test_user_without_restaurant_is_blocked(self):
        User.objects.create_user("lonely@x.com", "lonely@x.com", PASSWORD)
        client = Client()
        client.login(username="lonely@x.com", password=PASSWORD)
        self.assertEqual(client.get(reverse("restaurants:dashboard")).status_code, 403)

    def test_expired_subscription_is_blocked(self):
        sub = Restaurant.objects.get(name="Alpha Cafe").subscription
        sub.end_date = timezone.localdate() - timedelta(days=1)
        sub.start_date = sub.end_date - timedelta(days=14)
        sub.save()
        self.assertEqual(self.a.get(reverse("restaurants:dashboard")).status_code, 403)
        self.assertEqual(self.b.get(reverse("restaurants:dashboard")).status_code, 200)

    def test_switched_off_restaurant_is_blocked(self):
        Restaurant.objects.filter(name="Beta Dhaba").update(is_active=False)
        self.assertEqual(self.b.get(reverse("restaurants:dashboard")).status_code, 403)
        self.assertEqual(self.a.get(reverse("restaurants:dashboard")).status_code, 200)
