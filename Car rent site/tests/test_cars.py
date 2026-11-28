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
