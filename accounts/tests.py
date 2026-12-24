from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse


class LoginThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        User.objects.create_user(username="a@x.com", email="a@x.com", password="Right-pass-1")
        self.url = reverse("accounts:login")

    def bad(self, email="a@x.com"):
        return self.client.post(self.url, {"username": email, "password": "wrong"})

    def test_locks_after_five_wrong_passwords(self):
        for _ in range(5):
            self.assertEqual(self.bad().status_code, 200)
        # even the right password is refused while locked
        r = self.client.post(self.url, {"username": "a@x.com", "password": "Right-pass-1"})
        self.assertEqual(r.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_other_email_not_locked(self):
        for _ in range(5):
            self.bad()
        self.assertEqual(self.bad("b@x.com").status_code, 200)

    def test_email_case_does_not_bypass_lock(self):
        for _ in range(5):
            self.bad()
        self.assertEqual(self.bad("A@X.COM").status_code, 429)

    def test_success_resets_counter(self):
        for _ in range(4):
            self.bad()
        r = self.client.post(self.url, {"username": "a@x.com", "password": "Right-pass-1"})
        self.assertEqual(r.status_code, 302)
        self.client.logout()
        for _ in range(4):
            self.assertEqual(self.bad().status_code, 200)
