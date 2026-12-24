from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import Http404


def superuser_required(view):
    """Only you (a superuser) may enter. Everyone else gets 'not found', so the page looks like it does not exist."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise Http404
        return view(request, *args, **kwargs)

    return login_required(wrapper)
