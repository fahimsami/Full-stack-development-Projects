from decimal import Decimal

import pytest
from django.urls import reverse

from cars.models import Car
from core.templatetags.money import taka


def make_car(**kw):
    defaults = dict(
        name="Toyota Axio", brand="Toyota", model_year=2018, seats=4,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )
    defaults.update(kw)
    return Car.objects.create(**defaults)


@pytest.mark.django_db
def test_home_lists_only_active_cars(client):
    make_car(name="Visible Car")
    make_car(name="Hidden Car", is_active=False)
    html = client.get(reverse("home")).content.decode()
    assert "Visible Car" in html
    assert "Hidden Car" not in html


@pytest.mark.django_db
def test_car_detail_shows_prices(client):
    car = make_car()
    response = client.get(reverse("car_detail", args=[car.slug]))
    html = response.content.decode()
    assert response.status_code == 200
    assert "৳500" in html and "৳4,000" in html
    assert 'id="availability-calendar"' in html
    assert 'id="booking-form"' in html


@pytest.mark.django_db
def test_inactive_car_detail_404(client):
    car = make_car(is_active=False)
    assert client.get(reverse("car_detail", args=[car.slug])).status_code == 404


@pytest.mark.django_db
def test_slug_auto_generated_and_unique():
    a = make_car()
    b = make_car()
    assert a.slug == "toyota-axio"
    assert b.slug == "toyota-axio-2"


def test_taka_filter():
    assert taka(Decimal("4000.00")) == "৳4,000"
    assert taka(1234567) == "৳1,234,567"
    assert taka(Decimal("4000.50")) == "৳4,000.50"
    assert taka(None) == ""


# --- availability calendar ---
from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model

from bookings.models import Booking
from cars.models import BlockedPeriod

_TZ = ZoneInfo("Asia/Dhaka")


def _busy(client, car, **params):
    return client.get(reverse("car_busy_json", args=[car.slug]), params)


@pytest.mark.django_db
def test_busy_json_booked_and_unavailable_without_customer_data(client):
    car = make_car()
    user = get_user_model().objects.create_user(
        username="secretname", first_name="Karim", last_name="Rahman", password="x")
    Booking.objects.create(
        customer=user, car=car, start=datetime(2030, 1, 5, 9, tzinfo=_TZ),
        end=datetime(2030, 1, 5, 17, tzinfo=_TZ), rent=1, total=1, advance=1,
        status="confirmed", pickup_location="Secret Street")
    BlockedPeriod.objects.create(
        car=car, start=datetime(2030, 1, 10, 9, tzinfo=_TZ),
        end=datetime(2030, 1, 11, 9, tzinfo=_TZ), reason="Private repair")
    resp = _busy(client, car, start="2030-01-01T00:00:00+06:00", end="2030-02-01T00:00:00+06:00")
    assert resp.status_code == 200
    data = resp.json()
    assert {e["title"] for e in data} == {"Booked", "Unavailable"}
    booked = next(e for e in data if e["title"] == "Booked")
    assert booked["color"] == "#ef4444"
    # naive Dhaka wall-clock times (buffer of 1h around the 09:00-17:00 booking)
    assert booked["start"] == "2030-01-05T08:00:00"
    assert booked["end"] == "2030-01-05T18:00:00"
    assert next(e for e in data if e["title"] == "Unavailable")["color"] == "#9ca3af"
    body = resp.content.decode()
    for secret in ("Karim", "Rahman", "secretname", "Secret Street", "Private repair"):
        assert secret not in body
    assert all(set(e) == {"start", "end", "title", "color"} for e in data)


@pytest.mark.django_db
def test_busy_json_window_and_date_only_params(client):
    car = make_car()
    BlockedPeriod.objects.create(
        car=car, start=datetime(2030, 1, 10, 9, tzinfo=_TZ),
        end=datetime(2030, 1, 11, 9, tzinfo=_TZ))
    assert len(_busy(client, car, start="2030-01-01", end="2030-02-01").json()) == 1
    assert _busy(client, car, start="2030-03-01", end="2030-04-01").json() == []


@pytest.mark.django_db
def test_busy_json_default_window_and_bad_params(client):
    car = make_car()
    far = datetime(2035, 1, 10, 9, tzinfo=_TZ)
    BlockedPeriod.objects.create(car=car, start=far, end=far.replace(day=11))
    assert _busy(client, car, start="garbage").json() == []


@pytest.mark.django_db
def test_busy_json_inactive_404(client):
    car = make_car(is_active=False)
    assert _busy(client, car).status_code == 404


@pytest.mark.django_db
def test_detail_page_has_calendar_without_customer_data(client):
    car = make_car()
    body = client.get(reverse("car_detail", args=[car.slug])).content.decode()
    assert 'id="availability-calendar"' in body
    assert reverse("car_busy_json", args=[car.slug]) in body
