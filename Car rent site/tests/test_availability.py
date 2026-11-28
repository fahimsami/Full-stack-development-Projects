from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model

from bookings.availability import (
    SlotUnavailable, busy_periods, create_hold, expire_stale_holds, is_available,
)
from bookings.models import Booking
from bookings.pricing import quote
from cars.models import BlockedPeriod, Car
from core.models import SiteSettings

TZ = ZoneInfo("Asia/Dhaka")


def dt(day, hour, minute=0):
    return datetime(2030, 1, day, hour, minute, tzinfo=TZ)


@pytest.fixture(autouse=True)
def buffer_one_hour(db):
    site = SiteSettings.load()
    site.buffer_hours = 1
    site.save()


@pytest.fixture
def car(db):
    return Car.objects.create(
        name="Axio", brand="Toyota", model_year=2018,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="u", password="x")


def make_booking(car, user, start, end, status="confirmed", hold_expires_at=None):
    return Booking.objects.create(
        customer=user, car=car, start=start, end=end, rent=1000, total=1000,
        advance=300, status=status, hold_expires_at=hold_expires_at,
    )


def test_overlap_with_confirmed_is_unavailable(car, user):
    make_booking(car, user, dt(1, 8), dt(1, 10))
    assert not is_available(car, dt(1, 9), dt(1, 12))


def test_within_buffer_is_unavailable(car, user):
    make_booking(car, user, dt(1, 8), dt(1, 10))
    assert not is_available(car, dt(1, 10, 30), dt(1, 14))


def test_after_buffer_is_available(car, user):
    make_booking(car, user, dt(1, 8), dt(1, 10))
    assert is_available(car, dt(1, 11), dt(1, 14))


def test_live_hold_blocks(car, user):
    from django.utils import timezone
    make_booking(car, user, dt(1, 8), dt(1, 10), "pending_payment",
                 timezone.now() + timedelta(minutes=5))
    assert not is_available(car, dt(1, 9), dt(1, 12))


def test_expired_hold_does_not_block_and_is_marked_expired(car, user):
    from django.utils import timezone
    b = make_booking(car, user, dt(1, 8), dt(1, 10), "pending_payment",
                     timezone.now() - timedelta(minutes=1))
    assert is_available(car, dt(1, 9), dt(1, 12))
    b.refresh_from_db()
    assert b.status == "expired"
    assert expire_stale_holds() == 0


def test_cancelled_and_needs_refund_do_not_block(car, user):
    make_booking(car, user, dt(1, 8), dt(1, 10), "cancelled")
    make_booking(car, user, dt(1, 8), dt(1, 10), "needs_refund")
    assert is_available(car, dt(1, 8), dt(1, 10))


def test_blocked_period_for_all_cars_blocks(car):
    BlockedPeriod.objects.create(car=None, start=dt(2, 8), end=dt(2, 18), reason="Holiday")
    assert not is_available(car, dt(2, 9), dt(2, 12))
    assert busy_periods(car)[0][2] == "Unavailable"


def test_blocked_period_for_other_car_does_not_block(car):
    other = Car.objects.create(name="B", brand="B", model_year=2020,
                               hourly_rate=1, daily_rate=1)
    BlockedPeriod.objects.create(car=other, start=dt(2, 8), end=dt(2, 18))
    assert is_available(car, dt(2, 9), dt(2, 12))


def test_degenerate_blocked_period_is_ignored(car):
    BlockedPeriod.objects.create(car=car, start=dt(2, 10), end=dt(2, 8))
    assert is_available(car, dt(2, 9), dt(2, 12))
    assert busy_periods(car) == []


def test_busy_periods_padded_labelled_and_windowed(car, user):
    make_booking(car, user, dt(1, 8), dt(1, 10))
    make_booking(car, user, dt(5, 8), dt(5, 10))
    assert busy_periods(car) == [
        (dt(1, 7), dt(1, 11), "Booked"), (dt(5, 7), dt(5, 11), "Booked"),
    ]
    assert busy_periods(car, dt(4, 0), dt(6, 0)) == [(dt(5, 7), dt(5, 11), "Booked")]


def test_exclude_booking_id(car, user):
    b = make_booking(car, user, dt(1, 8), dt(1, 10))
    assert is_available(car, dt(1, 8), dt(1, 10), exclude_booking_id=b.pk)


def test_create_hold_twice_second_raises(car, user):
    q = quote(car, dt(3, 8), dt(3, 12), False, SiteSettings.load())
    data = {"pickup_location": "A", "destination": "B", "trip_note": "n",
            "driver_food_by_customer": False}
    b = create_hold(customer=user, car=car, start=dt(3, 8), end=dt(3, 12),
                    form_data=data, quote=q)
    assert b.status == "pending_payment"
    assert b.total == q.total and b.advance == q.advance
    assert b.hold_expires_at is not None
    assert b.code == f"BK{b.pk:06d}"
    with pytest.raises(SlotUnavailable):
        create_hold(customer=user, car=car, start=dt(3, 9), end=dt(3, 13),
                    form_data=data, quote=q)


def test_leading_edge_exactly_at_buffer_is_available(car, user):
    make_booking(car, user, dt(1, 12), dt(1, 14))
    assert is_available(car, dt(1, 8), dt(1, 11))
    assert not is_available(car, dt(1, 8), dt(1, 11, 1))


def test_code_on_unsaved_booking():
    assert Booking().code == "BK------"
