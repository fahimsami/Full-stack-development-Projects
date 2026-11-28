import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from cars.models import Car
from core.models import SiteSettings

DEMO_CARS = [
    {
        "name": "Toyota Noah", "brand": "Toyota", "model_year": 2018, "seats": 7,
        "fuel_type": "octane", "hourly_rate": 500, "daily_rate": 4000,
        "description": "Spacious 7-seater, ideal for families and group trips.",
    },
    {
        "name": "Toyota Axio", "brand": "Toyota", "model_year": 2017, "seats": 4,
        "fuel_type": "octane", "hourly_rate": 400, "daily_rate": 3000,
        "description": "Comfortable and economical sedan for city and highway.",
    },
]


class Command(BaseCommand):
    help = "Create site settings, two demo cars and (from env) the owner login. Safe to re-run."

    def handle(self, *args, **options):
        SiteSettings.load()
        # Only seed on an empty fleet, so cars the owner deleted or renamed
        # do not come back on every deploy.
        if Car.objects.exists():
            self.stdout.write("Cars already exist: skipping demo cars.")
        else:
            for data in DEMO_CARS:
                Car.objects.create(**data)
                self.stdout.write(f"Created: {data['name']}")

        email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not email or not password:
            self.stdout.write("ADMIN_EMAIL / ADMIN_PASSWORD not set: skipping staff user.")
            return
        User = get_user_model()
        if User.objects.filter(username=email).exists():
            self.stdout.write(f"Exists: staff user {email}")
            return
        User.objects.create_superuser(username=email, email=email, password=password)
        self.stdout.write(f"Created staff user {email}")
