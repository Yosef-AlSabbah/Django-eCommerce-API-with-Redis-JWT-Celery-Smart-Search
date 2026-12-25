from django.db import models
from django.utils import timezone


class OTPCode(models.Model):
    phone = models.CharField(max_length=15)
    code = models.CharField(max_length=6)
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0, help_text='Number of wrong guesses.')
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    def is_expired(self):
        return self.expires_at < timezone.now()

    def __str__(self):
        return f'Code for {self.phone}'
