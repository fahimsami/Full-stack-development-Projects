from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


class Car(models.Model):
    FUEL_CHOICES = [
        ("petrol", "Petrol"),
        ("diesel", "Diesel"),
        ("octane", "Octane"),
        ("cng", "CNG"),
        ("hybrid", "Hybrid"),
        ("electric", "Electric"),
    ]
    TRANSMISSION_CHOICES = [("automatic", "Automatic"), ("manual", "Manual")]

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    brand = models.CharField(max_length=80)
    model_year = models.PositiveIntegerField()
    seats = models.PositiveIntegerField(default=4)
    has_ac = models.BooleanField(default=True)
    fuel_type = models.CharField(max_length=20, choices=FUEL_CHOICES, default="petrol")
    transmission = models.CharField(
        max_length=20, choices=TRANSMISSION_CHOICES, default="automatic"
    )
    description = models.TextField(blank=True)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)
    daily_rate = models.DecimalField(max_digits=10, decimal_places=2)
    main_image = models.ImageField(upload_to="cars/", blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "car"
            slug, n = base, 1
            while Car.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)


class CarImage(models.Model):
    car = models.ForeignKey(Car, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="cars/")

    def __str__(self):
        return f"Image of {self.car}"


class BlockedPeriod(models.Model):
    """Admin-set unavailability. car=None blocks every car."""

    car = models.ForeignKey(
        Car, on_delete=models.CASCADE, null=True, blank=True,
        related_name="blocked_periods",
        help_text="Leave empty to block all cars.",
    )
    start = models.DateTimeField()
    end = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["start"]

    def __str__(self):
        return f"{self.car or 'All cars'}: {self.start:%Y-%m-%d %H:%M} - {self.end:%Y-%m-%d %H:%M}"

    def clean(self):
        if self.start and self.end and self.end <= self.start:
            raise ValidationError("End must be after start.")
