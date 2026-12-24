from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("restaurants.urls")),
    path("", include("menu.urls")),
    path("", include("orders.urls")),
    path("", include("superadmin.urls")),
    path("", include("core.urls")),
    # shortcut: Django serves uploaded photos itself, fine for a demo; move them to
    # a storage service (S3 or similar) before real restaurants depend on them
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
