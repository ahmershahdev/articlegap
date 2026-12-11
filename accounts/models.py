from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    wikimedia_id = models.PositiveBigIntegerField(unique=True, null=True, blank=True)
    wikimedia_username = models.CharField(max_length=255, blank=True)
