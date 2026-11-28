from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from cars.models import Car

from .availability import SlotUnavailable, create_hold, expire_stale_holds
from .forms import BookingForm, QuoteForm
from .models import Booking


@require_GET
def booking_quote(request, slug):
    car = get_object_or_404(Car, slug=slug, is_active=True)
    data = {
        "start": request.GET.get("start", ""),
        "end": request.GET.get("end", ""),
        "driver_food_by_customer": "0" if request.GET.get("driver_food") == "0" else "1",
    }
    form = QuoteForm(car, data)
    if not form.is_valid():
        errors = [str(e) for errs in form.errors.values() for e in errs]
        return JsonResponse({"ok": False, "errors": errors})
    q = form.quote
    return JsonResponse({
        "ok": True,
        "hours": q.hours,
        "full_days": q.full_days,
        "extra_hours": q.extra_hours,
        "rent": f"{q.rent:.2f}",
        "driver_food": f"{q.driver_food:.2f}",
        "food_days": q.food_days,
        "total": f"{q.total:.2f}",
        "advance": f"{q.advance:.2f}",
        "due_later": f"{q.due_later:.2f}",
        "advance_percent": str(form.site.advance_percent),
    })


@require_POST
def booking_create(request, slug):
    car = get_object_or_404(Car, slug=slug, is_active=True)
    if not request.user.is_authenticated:
        return redirect_to_login(car_url(car))
    form = BookingForm(car, request.POST)
    if form.is_valid():
        d = form.cleaned_data
        try:
            booking = create_hold(
                customer=request.user, car=car, start=d["start"], end=d["end"],
                form_data={
                    "pickup_location": d["pickup_location"],
                    "destination": d["destination"],
                    "trip_note": d["trip_note"],
                    "driver_food_by_customer": d["driver_food_by_customer"],
                },
                quote=form.quote,
            )
        except SlotUnavailable:
            form.add_error(None, "This car is not available for that time")
        else:
            return redirect("payment_start", booking_id=booking.pk)
    return render(request, "cars/detail.html", {
        "car": car, "images": car.images.all(), "form": form,
    })


def car_url(car):
    return reverse("car_detail", args=[car.slug])


@login_required
def my_bookings(request):
    expire_stale_holds()
    bookings = Booking.objects.filter(customer=request.user).select_related("car").prefetch_related("payments")
    return render(request, "bookings/my_bookings.html", {
        "bookings": bookings, "now": timezone.now(),
    })


@login_required
def booking_detail(request, pk):
    expire_stale_holds()
    booking = get_object_or_404(
        Booking.objects.select_related("car"), pk=pk, customer=request.user
    )
    return render(request, "bookings/booking_detail.html", {
        "booking": booking, "now": timezone.now(), "payments": booking.payments.all(),
    })
