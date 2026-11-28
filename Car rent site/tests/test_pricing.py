from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from bookings.pricing import Quote, quote
from cars.models import Car
from core.models import SiteSettings

DHAKA = ZoneInfo("Asia/Dhaka")


def make_car():
    return Car(
        name="Toyota Axio", brand="Toyota", model_year=2018, seats=4,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )


def make_settings(**kw):
    s = SiteSettings(advance_percent=30, driver_food_per_day=Decimal("500"))
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def dhaka(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=DHAKA)


def test_12h_same_day_with_driver_food_caps_rent_at_daily_rate():
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 21),
              driver_food_by_customer=True, settings=make_settings())
    assert q.hours == 12
    assert q.rent == Decimal("4000")
    assert q.driver_food == Decimal("500")
    assert q.food_days == 1
    assert q.total == Decimal("4500")
    assert q.advance == Decimal("1350")
    assert q.due_later == Decimal("3150")


def test_5h_without_driver_food():
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 14),
              driver_food_by_customer=False, settings=make_settings())
    assert q.hours == 5
    assert q.rent == Decimal("2500")
    assert q.driver_food == Decimal("0")
    assert q.food_days == 1
    assert q.total == Decimal("2500")
    assert q.advance == Decimal("750")
    assert q.due_later == Decimal("1750")


def test_26h_is_one_full_day_plus_two_hours():
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 2, 11),
              driver_food_by_customer=True, settings=make_settings())
    assert q.hours == 26
    assert q.full_days == 1
    assert q.extra_hours == 2
    assert q.rent == Decimal("5000")
    assert q.food_days == 2
    assert q.driver_food == Decimal("1000")


def test_partial_hours_round_up():
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 13, 30),
              driver_food_by_customer=False, settings=make_settings())
    assert q.hours == 5
    assert q.rent == Decimal("2500")


def test_overnight_across_midnight_counts_two_food_days():
    q = quote(make_car(), dhaka(2026, 12, 1, 21), dhaka(2026, 12, 2, 3),
              driver_food_by_customer=True, settings=make_settings())
    assert q.hours == 6
    assert q.food_days == 2
    assert q.driver_food == Decimal("1000")


def test_advance_rounds_up_to_whole_taka():
    car = make_car()
    # 2501 total is not reachable via rent alone, so use a custom daily rate.
    car.daily_rate = Decimal("2501")
    car.hourly_rate = Decimal("2501")
    q = quote(car, dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 10),
              driver_food_by_customer=False, settings=make_settings())
    assert q.total == Decimal("2501")
    assert q.advance == Decimal("751")
    assert q.due_later == Decimal("1750")


def test_quote_is_frozen_dataclass_with_decimal_money():
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 14),
              driver_food_by_customer=False, settings=make_settings())
    assert isinstance(q, Quote)
    for value in (q.rent, q.driver_food, q.total, q.advance, q.due_later):
        assert isinstance(value, Decimal)
    assert q.advance == q.advance.to_integral_value()
    with pytest.raises(FrozenInstanceError):
        q.total = Decimal("1")


def test_food_days_uses_dhaka_local_dates_not_utc():
    # 23:00 Dhaka Dec 1 is 17:00 UTC Dec 1 and 00:30 Dhaka Dec 2 is 18:30 UTC Dec 1,
    # so UTC dates would give 1 food day. Dhaka-local dates give 2.
    q = quote(make_car(), dhaka(2026, 12, 1, 23), dhaka(2026, 12, 2, 0, 30),
              driver_food_by_customer=True, settings=make_settings())
    assert q.food_days == 2


def test_uses_settings_values_not_hardcoded_ones():
    s = make_settings(advance_percent=50, driver_food_per_day=Decimal("700"))
    q = quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 14),
              driver_food_by_customer=True, settings=s)
    assert q.driver_food == Decimal("700")
    assert q.total == Decimal("3200")
    assert q.advance == Decimal("1600")
    assert q.due_later == Decimal("1600")


def test_accepts_plain_objects_with_same_attributes():
    car = SimpleNamespace(hourly_rate=Decimal("500"), daily_rate=Decimal("4000"))
    s = SimpleNamespace(advance_percent=30, driver_food_per_day=Decimal("500"))
    q = quote(car, dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 14),
              driver_food_by_customer=False, settings=s)
    assert q.total == Decimal("2500")


def test_end_not_after_start_raises():
    with pytest.raises(ValueError):
        quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 9),
              driver_food_by_customer=False, settings=make_settings())
    with pytest.raises(ValueError):
        quote(make_car(), dhaka(2026, 12, 1, 9), dhaka(2026, 12, 1, 8),
              driver_food_by_customer=False, settings=make_settings())
