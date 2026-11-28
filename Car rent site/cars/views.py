from django.shortcuts import get_object_or_404, render

from bookings.forms import BookingForm

from .models import Car


def car_detail(request, slug):
    car = get_object_or_404(Car, slug=slug, is_active=True)
    return render(request, "cars/detail.html", {
        "car": car, "images": car.images.all(), "form": BookingForm(car),
    })
