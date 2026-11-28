from django.conf import settings
from django.db import models
from django.utils import timezone


class Booking(models.Model):
    PENDING_PAYMENT = "pending_payment"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    NEEDS_REFUND = "needs_refund"
    STATUS_CHOICES = [
        (PENDING_PAYMENT, "Pending payment"),
        (CONFIRMED, "Confirmed"),
        (COMPLETED, "Completed"),
        (CANCELLED, "Cancelled"),
        (EXPIRED, "Expired"),
        (NEEDS_REFUND, "Needs refund"),
    ]

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings"
    )
    car = models.ForeignKey("cars.Car", on_delete=models.PROTECT, related_name="bookings")
    start = models.DateTimeField()
    end = models.DateTimeField()
    pickup_location = models.CharField(max_length=255, blank=True)
    destination = models.CharField(max_length=255, blank=True)
    trip_note = models.TextField(blank=True)
    driver_food_by_customer = models.BooleanField(default=False)
    rent = models.DecimalField(max_digits=10, decimal_places=2)
    driver_food = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    advance = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING_PAYMENT)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    rest_collected = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    @property
    def code(self) -> str:
        if self.pk is None:
            return "BK------"
        return f"BK{self.pk:06d}"

    @property
    def due_later(self):
        return self.total - self.advance

    @property
    def amount_paid(self):
        from decimal import Decimal

        total = sum((p.amount for p in self.payments.all() if p.status == "paid"), Decimal("0"))
        return total

    @property
    def remaining(self):
        """Total minus what has actually been paid online (display only)."""
        return max(self.total - self.amount_paid, 0)

    def __str__(self):
        return self.code
