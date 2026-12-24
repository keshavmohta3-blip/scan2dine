from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Our own User model. It works exactly like Django's default user,
    but because we created it now, we can safely add fields later
    without breaking the database.
    """
    # Unique, so two accounts can never share one email (needed for password reset).
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=15, blank=True)

    def __str__(self):
        return self.get_full_name() or self.username
