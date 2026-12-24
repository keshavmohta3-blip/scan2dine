from django.urls import path

from . import views

app_name = "menu"

urlpatterns = [
    path("dashboard/menu/", views.menu_manage, name="manage"),
    path("dashboard/menu/categories/add/", views.category_add, name="category_add"),
    path("dashboard/menu/categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path(
        "dashboard/menu/categories/<int:pk>/delete/", views.category_delete, name="category_delete"
    ),
    path("dashboard/menu/items/add/", views.item_add, name="item_add"),
    path("dashboard/menu/items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("dashboard/menu/items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("dashboard/menu/items/<int:pk>/toggle/", views.item_toggle, name="item_toggle"),
]
