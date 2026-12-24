from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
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