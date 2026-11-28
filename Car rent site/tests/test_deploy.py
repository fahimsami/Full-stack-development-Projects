import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from cars.models import Car
from core.models import SiteSettings

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("01712-345678", "8801712345678"),
        ("+880 1712 345678", "8801712345678"),
        ("8801712345678", "8801712345678"),
        ("(01712) 345 678", "8801712345678"),
        ("", ""),
    ],
)
def test_whatsapp_link_digits_only(raw, expected):
    assert SiteSettings(whatsapp=raw).whatsapp_link == expected


@pytest.mark.django_db
def test_home_uses_whatsapp_link(client):
    s = SiteSettings.load()
    s.whatsapp = "+880 1712-345678"
    s.save()
    assert "https://wa.me/8801712345678" in client.get("/").content.decode()


@pytest.mark.django_db
def test_seed_demo_creates_cars_and_is_idempotent(monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    call_command("seed_demo")
    call_command("seed_demo")
    assert SiteSettings.objects.count() == 1
    assert Car.objects.count() == 2
    noah = Car.objects.get(name="Toyota Noah")
    assert (noah.seats, noah.hourly_rate, noah.daily_rate) == (7, 500, 4000)
    axio = Car.objects.get(name="Toyota Axio")
    assert (axio.seats, axio.hourly_rate, axio.daily_rate) == (4, 400, 3000)
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_seed_demo_does_not_recreate_deleted_cars(monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    call_command("seed_demo")
    Car.objects.get(name="Toyota Axio").delete()
    call_command("seed_demo")
    assert list(Car.objects.values_list("name", flat=True)) == ["Toyota Noah"]


@pytest.mark.django_db
def test_seed_demo_creates_staff_user_once(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "Owner@Example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "s3cret-pass-123")
    call_command("seed_demo")
    call_command("seed_demo")
    users = get_user_model().objects.all()
    assert users.count() == 1
    u = users.get()
    assert u.username == "owner@example.com" and u.email == "owner@example.com"
    assert u.is_staff and u.is_superuser and u.check_password("s3cret-pass-123")


def _settings_import(**env):
    # Set SECRET_KEY/DEBUG explicitly so a local .env cannot supply them.
    full = {**os.environ, "SECRET_KEY": "", "DEBUG": "True"}
    full.update(env)
    return subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=ROOT, env=full, capture_output=True, text=True,
    )


def test_production_requires_real_secret_key():
    result = _settings_import(DEBUG="False")
    assert result.returncode != 0 and "SECRET_KEY" in result.stderr
    result = _settings_import(DEBUG="False", SECRET_KEY="dev-insecure-change-me")
    assert result.returncode != 0
    assert _settings_import(DEBUG="False", SECRET_KEY="x" * 60).returncode == 0
