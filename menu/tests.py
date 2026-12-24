import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from restaurants.models import Restaurant, RestaurantUser

from .models import MenuCategory, MenuItem

User = get_user_model()
PASSWORD = "Str0ng-Pass-123"
MEDIA = tempfile.mkdtemp()


def register(client, name, email):
    client.post(
        reverse("restaurants:register"),
        {
            "restaurant_name": name, "phone": "9876543210", "address": "12 Main Road",
            "city": "Delhi", "owner_name": "Owner", "email": email,
            "password1": PASSWORD, "password2": PASSWORD,
        },
    )


def picture(fmt="PNG", size=(2000, 1000), name="dish.png"):
    buffer = io.BytesIO()
    Image.new("RGB", size, "orange").save(buffer, fmt)
    return SimpleUploadedFile(name, buffer.getvalue())


def make_item(restaurant, category, name="Paneer Tikka", price="180", **extra):
    return MenuItem.objects.create(
        restaurant=restaurant, category=category, name=name, price=price, **extra
    )


@override_settings(MEDIA_ROOT=MEDIA)
class MenuBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.a = Client()
        self.b = Client()
        register(self.a, "Alpha Cafe", "a@x.com")
        register(self.b, "Beta Cafe", "b@x.com")
        self.alpha = Restaurant.objects.get(name="Alpha Cafe")
        self.beta = Restaurant.objects.get(name="Beta Cafe")
        self.starters = MenuCategory.objects.create(restaurant=self.alpha, name="Starters")
        self.beta_cat = MenuCategory.objects.create(restaurant=self.beta, name="Mains")

    def staff_client(self):
        staff = User.objects.create_user("staff@x.com", "staff@x.com", PASSWORD)
        RestaurantUser.objects.create(user=staff, restaurant=self.alpha, role="staff")
        client = Client()
        client.login(username="staff@x.com", password=PASSWORD)
        return client

    def post_item(self, client, **extra):
        data = {"category": self.starters.pk, "name": "Dal Makhani", "description": "",
                "price": "220", "food_type": "veg", "is_available": "on"}
        data.update(extra)
        return client.post(reverse("menu:item_add"), data)


class CategoryTests(MenuBase):
    def test_owner_adds_category(self):
        response = self.a.post(reverse("menu:category_add"), {"name": "Drinks", "sort_order": 2, "is_active": "on"})
        self.assertRedirects(response, reverse("menu:manage"))
        self.assertTrue(MenuCategory.objects.filter(restaurant=self.alpha, name="Drinks").exists())

    def test_duplicate_name_is_rejected_ignoring_case(self):
        response = self.a.post(reverse("menu:category_add"), {"name": "starters", "sort_order": 0})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MenuCategory.objects.filter(restaurant=self.alpha).count(), 1)

    def test_same_name_is_fine_in_another_restaurant(self):
        response = self.b.post(reverse("menu:category_add"), {"name": "Starters", "sort_order": 0})
        self.assertRedirects(response, reverse("menu:manage"))

    def test_category_with_dishes_cannot_be_deleted(self):
        make_item(self.alpha, self.starters)
        self.a.post(reverse("menu:category_delete", args=[self.starters.pk]))
        self.assertTrue(MenuCategory.objects.filter(pk=self.starters.pk).exists())
        self.assertEqual(MenuItem.objects.count(), 1)

    def test_empty_category_can_be_deleted(self):
        self.a.post(reverse("menu:category_delete", args=[self.starters.pk]))
        self.assertFalse(MenuCategory.objects.filter(pk=self.starters.pk).exists())


class ItemTests(MenuBase):
    def test_owner_adds_item(self):
        response = self.post_item(self.a)
        self.assertRedirects(response, reverse("menu:manage"))
        item = MenuItem.objects.get(name="Dal Makhani")
        self.assertEqual(item.restaurant, self.alpha)

    def test_bad_prices_are_rejected(self):
        for bad in ("0", "-5", "100000", "abc", ""):
            self.post_item(self.a, price=bad, name="X" + bad)
        self.assertEqual(MenuItem.objects.count(), 0)

    def test_paise_price_is_kept(self):
        self.post_item(self.a, price="180.50")
        self.assertEqual(str(MenuItem.objects.get().price), "180.50")

    def test_category_of_another_restaurant_is_rejected(self):
        self.post_item(self.a, category=self.beta_cat.pk)
        self.assertEqual(MenuItem.objects.count(), 0)

    def test_owner_edits_item(self):
        item = make_item(self.alpha, self.starters)
        self.a.post(reverse("menu:item_edit", args=[item.pk]), {
            "category": self.starters.pk, "name": "Paneer Tikka", "description": "",
            "price": "199", "food_type": "veg", "is_available": "on"})
        item.refresh_from_db()
        self.assertEqual(str(item.price), "199.00")

    def test_big_photo_is_shrunk_to_a_small_jpeg(self):
        self.post_item(self.a, image=picture())
        item = MenuItem.objects.get()
        self.assertTrue(item.image.name.endswith(".jpg"))
        with Image.open(item.image.path) as saved:
            self.assertEqual(saved.format, "JPEG")
            self.assertLessEqual(max(saved.size), 900)

    def test_fake_and_wrong_type_photos_are_rejected(self):
        fake = SimpleUploadedFile("evil.jpg", b"this is not a picture")
        self.post_item(self.a, image=fake, name="Fake")
        self.post_item(self.a, image=picture("GIF", (50, 50), "a.gif"), name="Gif")
        self.post_item(self.a, image=picture("BMP", (50, 50), "a.bmp"), name="Bmp")
        self.assertEqual(MenuItem.objects.count(), 0)

    def test_delete_item_removes_photo_file(self):
        self.post_item(self.a, image=picture(size=(100, 100)))
        item = MenuItem.objects.get()
        path = item.image.path
        self.a.post(reverse("menu:item_delete", args=[item.pk]))
        self.assertFalse(MenuItem.objects.exists())
        import os
        self.assertFalse(os.path.exists(path))

    def test_toggle_flips_availability(self):
        item = make_item(self.alpha, self.starters)
        self.a.post(reverse("menu:item_toggle", args=[item.pk]))
        item.refresh_from_db()
        self.assertFalse(item.is_available)
        self.a.post(reverse("menu:item_toggle", args=[item.pk]))
        item.refresh_from_db()
        self.assertTrue(item.is_available)

    def test_toggle_needs_post(self):
        item = make_item(self.alpha, self.starters)
        self.assertEqual(self.a.get(reverse("menu:item_toggle", args=[item.pk])).status_code, 405)


class IsolationAndRoleTests(MenuBase):
    def setUp(self):
        super().setUp()
        self.item = make_item(self.alpha, self.starters)

    def test_other_restaurant_cannot_touch_my_rows(self):
        edit = reverse("menu:item_edit", args=[self.item.pk])
        self.assertEqual(self.b.get(edit).status_code, 404)
        self.assertEqual(self.b.post(reverse("menu:item_delete", args=[self.item.pk])).status_code, 404)
        self.assertEqual(self.b.post(reverse("menu:item_toggle", args=[self.item.pk])).status_code, 404)
        self.assertEqual(self.b.get(reverse("menu:category_edit", args=[self.starters.pk])).status_code, 404)
        self.assertEqual(self.b.post(reverse("menu:category_delete", args=[self.starters.pk])).status_code, 404)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_available)

    def test_manage_page_lists_only_own_menu(self):
        page = self.b.get(reverse("menu:manage"))
        self.assertNotContains(page, "Paneer Tikka")
        self.assertContains(page, "Mains")

    def test_anonymous_is_sent_to_login(self):
        response = Client().get(reverse("menu:manage"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_staff_can_toggle_but_not_edit(self):
        staff = self.staff_client()
        staff.post(reverse("menu:item_toggle", args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_available)
        self.assertEqual(staff.get(reverse("menu:item_add")).status_code, 403)
        self.assertEqual(staff.get(reverse("menu:item_edit", args=[self.item.pk])).status_code, 403)
        self.assertEqual(staff.post(reverse("menu:item_delete", args=[self.item.pk])).status_code, 403)
        self.assertEqual(staff.get(reverse("menu:category_add")).status_code, 403)

    def test_staff_page_hides_add_buttons(self):
        page = self.staff_client().get(reverse("menu:manage"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Add dish")


@override_settings(MEDIA_ROOT=MEDIA)
class PublicMenuTests(MenuBase):
    def setUp(self):
        super().setUp()
        from restaurants.models import DiningTable
        DiningTable.objects.create(restaurant=self.alpha, number=1)
        self.url = reverse("restaurants:customer_table", args=["alpha-cafe", 1])

    def test_shows_available_and_unavailable_dishes(self):
        make_item(self.alpha, self.starters, "Paneer Tikka", "180")
        make_item(self.alpha, self.starters, "Hara Bhara Kabab", "150.50", is_available=False)
        page = self.client.get(self.url)
        self.assertContains(page, "Paneer Tikka")
        self.assertContains(page, "&#8377;180<")
        self.assertContains(page, "&#8377;150.5")  # floatformat keeps real paise only
        self.assertContains(page, "Unavailable")
        self.assertContains(page, 'id="menu-search"')

    def test_veg_and_non_veg_marks(self):
        make_item(self.alpha, self.starters, "Veg Dish")
        make_item(self.alpha, self.starters, "Chicken Tikka", food_type="non_veg")
        page = self.client.get(self.url)
        self.assertContains(page, 'aria-label="Vegetarian"')
        self.assertContains(page, 'aria-label="Non-vegetarian"')

    def test_hidden_empty_and_foreign_content_is_not_shown(self):
        hidden = MenuCategory.objects.create(restaurant=self.alpha, name="Secret", is_active=False)
        make_item(self.alpha, hidden, "Hidden Dish")
        MenuCategory.objects.create(restaurant=self.alpha, name="Empty Section")
        make_item(self.beta, self.beta_cat, "Beta Burger")
        make_item(self.alpha, self.starters, "Visible Dish")
        page = self.client.get(self.url)
        for text in ("Hidden Dish", "Secret", "Empty Section", "Beta Burger"):
            self.assertNotContains(page, text)
        self.assertContains(page, "Visible Dish")

    def test_takeaway_page_shows_menu_too(self):
        make_item(self.alpha, self.starters, "Paneer Tikka")
        page = self.client.get(reverse("restaurants:customer_takeaway", args=["alpha-cafe"]))
        self.assertContains(page, "Paneer Tikka")

    def test_empty_menu_shows_friendly_message(self):
        self.assertContains(self.client.get(self.url), "menu is being updated")

    def test_query_count_does_not_grow_with_dishes(self):
        make_item(self.alpha, self.starters, "One")
        self.client.get(self.url)  # warm up
        with CaptureQueriesContext(connection) as few:
            self.client.get(self.url)
        for i in range(10):
            make_item(self.alpha, self.starters, f"Dish {i}")
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.url)
        self.assertEqual(len(few), len(many))

    def test_blocked_restaurant_leaks_no_menu(self):
        make_item(self.alpha, self.starters, "Paneer Tikka")
        sub = self.alpha.subscription
        sub.end_date = timezone.localdate() - timedelta(days=1)
        sub.start_date = sub.end_date - timedelta(days=14)
        sub.save()
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 503)
        self.assertNotContains(page, "Paneer Tikka", status_code=503)
