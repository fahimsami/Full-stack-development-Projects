from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from cars.models import BlockedPeriod, Car
from core.models import SiteSettings

from .models import Booking


class SlotUnavailable(Exception):
    pass


def expire_stale_holds() -> int:
    return Booking.objects.filter(
        status=Booking.PENDING_PAYMENT, hold_expires_at__lte=timezone.now()
    ).update(status=Booking.EXPIRED)


def _buffer() -> timedelta:
    return timedelta(hours=SiteSettings.load().buffer_hours)


def _blocking_bookings(car, now):
    """Bookings that currently block a slot: confirmed, or a live payment hold."""
    return Booking.objects.filter(car=car).filter(
        Q(status=Booking.CONFIRMED)
        | Q(status=Booking.PENDING_PAYMENT, hold_expires_at__gt=now)
    )


def busy_periods(car, window_start=None, window_end=None):
    """Padded busy intervals [start - buffer, end + buffer) as (start, end, label)."""
    expire_stale_holds()
    buffer = _buffer()
    periods = []

    for b in _blocking_bookings(car, timezone.now()):
        periods.append((b.start - buffer, b.end + buffer, "Booked"))

    blocked = BlockedPeriod.objects.filter(Q(car=car) | Q(car__isnull=True))
    for p in blocked:
        if p.end <= p.start:
            continue
        periods.append((p.start - buffer, p.end + buffer, "Unavailable"))

    if window_start is not None:
        periods = [p for p in periods if p[1] > window_start]
    if window_end is not None:
        periods = [p for p in periods if p[0] < window_end]
    periods.sort(key=lambda p: p[0])
    return periods


def is_available(car, start, end, exclude_booking_id=None) -> bool:
    expire_stale_holds()
    buffer = _buffer()

    bookings = _blocking_bookings(car, timezone.now()).filter(
        start__lt=end + buffer, end__gt=start - buffer
    )
    if exclude_booking_id is not None:
        bookings = bookings.exclude(pk=exclude_booking_id)
    if bookings.exists():
        return False

    blocked = BlockedPeriod.objects.filter(
        Q(car=car) | Q(car__isnull=True),
        start__lt=end + buffer,
        end__gt=start - buffer,
    )
    return not any(p.end > p.start for p in blocked)


def create_hold(*, customer, car, start, end, form_data: dict, quote) -> Booking:
    with transaction.atomic():
        Car.objects.select_for_update().get(pk=car.pk)
        if not is_available(car, start, end):
            raise SlotUnavailable("This car is not available for the selected time.")
        hold_minutes = SiteSettings.load().hold_minutes
        return Booking.objects.create(
            customer=customer,
            car=car,
            start=start,
            end=end,
            pickup_location=form_data.get("pickup_location", ""),
            destination=form_data.get("destination", ""),
            trip_note=form_data.get("trip_note", ""),
            driver_food_by_customer=form_data.get("driver_food_by_customer", False),
            rent=quote.rent,
            driver_food=quote.driver_food,
            total=quote.total,
            advance=quote.advance,
            status=Booking.PENDING_PAYMENT,
            hold_expires_at=timezone.now() + timedelta(minutes=hold_minutes),
        )
