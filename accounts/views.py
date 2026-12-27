from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
from django.shortcuts import redirect
from django.urls import reverse_lazy

from .forms import EmailLoginForm

MAX_FAILS = 5
LOCK_SECONDS = 15 * 60


class ThrottledLoginView(LoginView):
    """Login that locks an email for 15 minutes after 5 wrong passwords."""

    template_name = "accounts/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True

    def _key(self):
        email = (self.request.POST.get("username") or "").strip().lower()
        return "loginfail:" + email[:254]

    def post(self, request, *args, **kwargs):
        if cache.get(self._key(), 0) >= MAX_FAILS:
            form = self.get_form()
            form.add_error(None, "Too many wrong attempts. Please try again after 15 minutes.")
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        # shortcut: counter lives in per-process memory, move CACHES to Redis/DB cache when running several workers
        key = self._key()
        cache.set(key, cache.get(key, 0) + 1, LOCK_SECONDS)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)


class PasswordChangeView(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("restaurants:dashboard")
    success_message = "Your password was changed."


RESET_PER_EMAIL = 3
RESET_PER_SITE = 60
RESET_WINDOW = 60 * 60


def _hit(key, limit):
    """Count one request in the last hour. False once the limit is passed."""
    cache.add(key, 0, RESET_WINDOW)
    return cache.incr(key) <= limit


class ThrottledPasswordResetView(auth_views.PasswordResetView):
    """Always answers the same way, so nobody can learn which emails have an account."""

    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def form_valid(self, form):
        email = form.cleaned_data["email"].strip().lower()
        # shortcut: counters live in per-process memory, move CACHES to Redis/DB cache when running several workers
        if _hit("resetmail:" + email[:254], RESET_PER_EMAIL) and _hit("resetsite", RESET_PER_SITE):
            return super().form_valid(form)  # Django logs a failed send and carries on, so errors never reveal an account
        return redirect(self.get_success_url())


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")

    def form_valid(self, form):
        # someone who just reset the password should not stay locked out by earlier wrong tries
        cache.delete("loginfail:" + form.user.email.strip().lower()[:254])
        return super().form_valid(form)