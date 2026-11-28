from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from cars.models import Car

TZ = ZoneInfo("Asia/Dhaka")


@pytest.fixture
def car(db):
    return Car.objects.create(
        name="Axio", brand="Toyota", model_year=2018,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="u1", password="pw12345!")


@pytest.fixture
def logged(client, user):
    client.force_login(user)
    return client


def local(dt):
    return dt.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")


def payload(**kw):
    start = (timezone.now().astimezone(TZ) + timedelta(days=3)).replace(hour=8, minute=0, second=0, microsecond=0)
    data = {
        "start": local(start),
        "end": local(start + timedelta(hours=5)),
        "pickup_location": "Dhanmondi",
        "destination": "Sylhet",
        "trip_note": "",
        "driver_food_by_customer": "1",
    }
    data.update(kw)
    return data


def test_anonymous_post_redirects_to_login(client, car):
    r = client.post(reverse("booking_create", args=[car.slug]), payload())
    assert r.status_code == 302
    assert r["Location"].startswith(reverse("login"))
    assert "next=" + reverse("car_detail", args=[car.slug]) in r["Location"]
    assert Booking.objects.count() == 0


@pytest.mark.parametrize("override,message", [
    (lambda p: {"end": p["start"]}, "End must be after start"),
    (lambda p: {"start": local(timezone.now() - timedelta(days=1)),
                "end": local(timezone.now() + timedelta(hours=6))}, "Start time is in the past"),
    (lambda p: {"end": local(datetime.strptime(p["start"], "%Y-%m-%dT%H:%M").replace(tzinfo=TZ)
                             + timedelta(hours=1))}, "Minimum booking is 3 hours"),
])
def test_validation_errors(logged, car, override, message):
    data = payload()
    data.update(override(data))
    r = logged.post(reverse("booking_create", args=[car.slug]), data)
    assert r.status_code == 200
    assert message in r.content.decode()
    assert Booking.objects.count() == 0


def test_unavailable_error(logged, car, user):
    data = payload()
    start = datetime.strptime(data["start"], "%Y-%m-%dT%H:%M").replace(tzinfo=TZ)
    Booking.objects.create(
        customer=user, car=car, start=start, end=start + timedelta(hours=5),
        rent=1, total=1, advance=1, status=Booking.CONFIRMED,
    )
    r = logged.post(reverse("booking_create", args=[car.slug]), data)
    assert r.status_code == 200
    assert "This car is not available for that time" in r.content.decode()
    assert Booking.objects.count() == 1


def test_valid_post_creates_pending_booking(logged, car, user):
    r = logged.post(reverse("booking_create", args=[car.slug]), payload(), follow=False)
    b = Booking.objects.get()
    assert r.status_code == 302
    assert r["Location"] == reverse("payment_start", args=[b.pk])
    assert b.status == Booking.PENDING_PAYMENT
    assert b.customer == user
    assert b.rent == Decimal("2500.00")
    assert b.driver_food == Decimal("500.00")
    assert b.total == Decimal("3000.00")
    assert b.advance == Decimal("900.00")
    assert b.driver_food_by_customer is True
    assert b.start.astimezone(TZ).strftime("%Y-%m-%dT%H:%M") == payload()["start"]


def test_self_arranged_food_has_no_food_charge(logged, car):
    logged.post(reverse("booking_create", args=[car.slug]), payload(driver_food_by_customer="0"))
    b = Booking.objects.get()
    assert b.driver_food == 0 and b.total == Decimal("2500.00")


def test_missing_required_fields_rejected(logged, car):
    r = logged.post(reverse("booking_create", args=[car.slug]), payload(pickup_location=""))
    assert r.status_code == 200
    assert Booking.objects.count() == 0


def test_inactive_car_not_bookable(logged, car):
    car.is_active = False
    car.save()
    r = logged.post(reverse("booking_create", args=[car.slug]), payload())
    assert r.status_code == 404


def test_quote_json_valid(client, car):
    d = payload()
    r = client.get(reverse("booking_quote", args=[car.slug]),
                   {"start": d["start"], "end": d["end"], "driver_food": "1"})
    j = r.json()
    assert j["ok"] is True
    assert j["total"] == "3000.00"
    assert j["rent"] == "2500.00"
    assert j["advance"] == "900.00"
    assert j["due_later"] == "2100.00"
    assert j["advance_percent"] == "30"


def test_quote_json_self_food(client, car):
    d = payload()
    j = client.get(reverse("booking_quote", args=[car.slug]),
                   {"start": d["start"], "end": d["end"], "driver_food": "0"}).json()
    assert j["driver_food"] == "0.00" and j["total"] == "2500.00"


def test_quote_json_invalid(client, car):
    d = payload()
    j = client.get(reverse("booking_quote", args=[car.slug]),
                   {"start": d["start"], "end": d["start"]}).json()
    assert j == {"ok": False, "errors": ["End must be after start"]}


def test_quote_json_missing_params(client, car):
    r = client.get(reverse("booking_quote", args=[car.slug]))
    assert r.status_code == 200 and r.json()["ok"] is False


def make_booking(user, car, **kw):
    start = timezone.now() + timedelta(days=10)
    defaults = dict(customer=user, car=car, start=start, end=start + timedelta(hours=5),
                    rent=2500, total=2500, advance=750, status=Booking.CONFIRMED,
                    pickup_location="A", destination="B")
    defaults.update(kw)
    return Booking.objects.create(**defaults)


def test_booking_detail_owner_only(client, car, user):
    b = make_booking(user, car)
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    client.force_login(other)
    assert client.get(reverse("booking_detail", args=[b.pk])).status_code == 404
    client.force_login(user)
    r = client.get(reverse("booking_detail", args=[b.pk]))
    assert r.status_code == 200
    assert b.code in r.content.decode()


def test_my_bookings_lists_only_own(client, car, user):
    mine = make_booking(user, car)
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    theirs = make_booking(other, car, start=timezone.now() + timedelta(days=20),
                          end=timezone.now() + timedelta(days=20, hours=5))
    client.force_login(user)
    html = client.get(reverse("my_bookings")).content.decode()
    assert mine.code in html and theirs.code not in html


def test_my_bookings_requires_login(client):
    r = client.get(reverse("my_bookings"))
    assert r.status_code == 302 and r["Location"].startswith(reverse("login"))


def test_complete_payment_link_only_for_live_hold(client, car, user):
    live = make_booking(user, car, status=Booking.PENDING_PAYMENT,
                        hold_expires_at=timezone.now() + timedelta(minutes=10))
    client.force_login(user)
    assert reverse("payment_start", args=[live.pk]) in client.get(reverse("my_bookings")).content.decode()
    live.hold_expires_at = timezone.now() - timedelta(minutes=1)
    live.save()
    assert "Complete payment" not in client.get(reverse("my_bookings")).content.decode()


def test_car_page_shows_form_and_login_button_for_anonymous(client, car):
    html = client.get(reverse("car_detail", args=[car.slug])).content.decode()
    assert "Book this car" in html and 'type="datetime-local"' in html
    assert "Log in to book" in html


def test_car_page_shows_submit_for_logged_in(logged, car):
    html = logged.get(reverse("car_detail", args=[car.slug])).content.decode()
    assert "Pay advance" in html and "Log in to book" not in html


def test_nav_my_bookings_only_when_logged_in(client, logged, car):
    assert reverse("my_bookings") in logged.get(reverse("home")).content.decode()
    client.logout()
    assert reverse("my_bookings") not in client.get(reverse("home")).content.decode()
