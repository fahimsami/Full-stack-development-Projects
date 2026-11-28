from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal

from django.utils import timezone


@dataclass(frozen=True)
class Quote:
    hours: int
    full_days: int
    extra_hours: int
    rent: Decimal
    driver_food: Decimal
    food_days: int
    total: Decimal
    advance: Decimal
    due_later: Decimal


def _ceil_div(a: timedelta, b: timedelta) -> int:
    return -((-a) // b)


def quote(car, start: datetime, end: datetime, driver_food_by_customer: bool, settings) -> Quote:
    """Price a rental. Reads attributes only; does not validate minimum hours (form's job)."""
    if end <= start:
        raise ValueError("end must be after start")

    hourly = Decimal(car.hourly_rate)
    daily = Decimal(car.daily_rate)

    hours = _ceil_div(end - start, timedelta(hours=1))
    full_days, extra_hours = divmod(hours, 24)
    rent = full_days * daily + min(extra_hours * hourly, daily)

    # Distinct Dhaka-local dates covered by [start, end - 1s]. Clamped so that a
    # positive but sub-second duration still counts its start date.
    first_date = timezone.localtime(start).date()
    last_moment = max(start, end - timedelta(seconds=1))
    last_date = timezone.localtime(last_moment).date()
    food_days = (last_date - first_date).days + 1

    driver_food = (
        Decimal(food_days) * Decimal(settings.driver_food_per_day)
        if driver_food_by_customer
        else Decimal("0")
    )

    total = rent + driver_food
    advance = (total * settings.advance_percent / 100).to_integral_value(rounding=ROUND_CEILING)
    due_later = total - advance

    return Quote(
        hours=hours,
        full_days=full_days,
        extra_hours=extra_hours,
        rent=rent,
        driver_food=driver_food,
        food_days=food_days,
        total=total,
        advance=advance,
        due_later=due_later,
    )
