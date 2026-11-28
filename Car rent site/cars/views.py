from datetime import datetime, time, timedelta

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from bookings.availability import busy_periods
from bookings.forms import BookingForm

from .models import Car


def car_detail(request, slug):
    car = get_object_or_404(Car, slug=slug, is_active=True)
    return render(request, "cars/detail.html", {
        "car": car, "images": car.images.all(), "form": BookingForm(car),
    })


BUSY_COLORS = {"Booked": "#ef4444", "Unavailable": "#9ca3af"}


def _parse_window_param(value):
    """Aware datetime from an ISO datetime or date-only string, else None."""
    if not value:
        return None
    try:
        dt = parse_datetime(value)
        if dt is None:
            day = parse_date(value)
            if day is None:
                return None
            dt = datetime.combine(day, time.min)
    except ValueError:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def _dhaka_naive(value):
    """Dhaka wall-clock time without offset, so the calendar shows it as written."""
    return timezone.localtime(value).replace(tzinfo=None).isoformat()


def car_busy_json(request, slug):
    car = get_object_or_404(Car, slug=slug, is_active=True)
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    start = _parse_window_param(request.GET.get("start")) or today - timedelta(days=7)
    end = _parse_window_param(request.GET.get("end")) or today + timedelta(days=120)
    events = [
        {
            "start": _dhaka_naive(s),
            "end": _dhaka_naive(e),
            "title": label,
            "color": BUSY_COLORS[label],
        }
        for s, e, label in busy_periods(car, start, end)
    ]
    return JsonResponse(events, safe=False)
