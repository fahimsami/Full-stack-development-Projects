from decimal import Decimal

from django.db import models


class SiteSettings(models.Model):
    """Singleton row (pk=1) holding business info and booking/payment rules."""

    business_name = models.CharField(max_length=120, default="Car Rental")
    phone = models.CharField(max_length=40, blank=True)
    whatsapp = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    about = models.TextField(blank=True)

    advance_percent = models.PositiveIntegerField(default=30)
    driver_food_per_day = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("500")
    )
    min_hours = models.PositiveIntegerField(default=3)
    buffer_hours = models.PositiveIntegerField(default=1)
    hold_minutes = models.PositiveIntegerField(default=15)

    ssl_store_id = models.CharField(max_length=100, default="testbox")
    ssl_store_password = models.CharField(max_length=100, default="qwerty")
    ssl_sandbox = models.BooleanField(default=True)

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return self.business_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @property
    def whatsapp_link(self):
        """Digits-only number for wa.me links; local 01... numbers get 88 prefixed."""
        digits = "".join(ch for ch in self.whatsapp if ch.isdigit())
        if digits.startswith("01"):
            digits = "88" + digits
        return digits

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
