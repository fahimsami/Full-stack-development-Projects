from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from bookings.availability import expire_stale_holds
from bookings.models import Booking
from cars.models import BlockedPeriod, Car, CarImage
from core.models import SiteSettings
from payments.models import Payment

from .forms import BlockedPeriodForm, CarForm, SiteSettingsForm


def staff_only(view):
    return staff_member_required(view, login_url="login")


@staff_only
def dash_home(request):
    expire_stale_holds()
    now = timezone.now()
    local = timezone.localtime(now)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    month_start = day_start.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)

    confirmed = Booking.objects.filter(status=Booking.CONFIRMED).select_related("car", "customer")
    today = confirmed.filter(start__lt=day_end, end__gte=day_start).order_by("start")
    upcoming = confirmed.filter(start__gte=now, start__lt=now + timedelta(days=7)).order_by("start")
    advance_month = Payment.objects.filter(
        status=Payment.PAID, paid_at__gte=month_start, paid_at__lt=next_month
    ).aggregate(total=Sum("amount"))["total"] or 0
    return render(request, "dashboard/home.html", {
        "nav": "home",
        "today": today,
        "upcoming": upcoming,
        "pending_count": Booking.objects.filter(status=Booking.PENDING_PAYMENT).count(),
        "advance_month": advance_month,
        "refunds": Booking.objects.filter(status=Booking.NEEDS_REFUND).select_related("car", "customer"),
        "double_paid": Booking.objects.annotate(
            paid_count=Count("payments", filter=Q(payments__status=Payment.PAID))
        ).filter(paid_count__gt=1).select_related("car", "customer"),
        "month_label": local.strftime("%B %Y"),
    })


# ---- Cars ----

@staff_only
def dash_cars(request):
    return render(request, "dashboard/cars.html", {"nav": "cars", "cars": Car.objects.all()})


def _photo_storage_missing():
    return not settings.DEBUG and not settings.AWS_STORAGE_BUCKET_NAME


def _save_car(form):
    car = form.save()
    for f in form.cleaned_data.get("extra_images") or []:
        CarImage.objects.create(car=car, image=f)
    return car


@staff_only
def dash_car_add(request):
    form = CarForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        car = _save_car(form)
        messages.success(request, f"{car.name} was added.")
        return redirect("dash_car_edit", pk=car.pk)
    return render(request, "dashboard/car_form.html", {"nav": "cars", "form": form, "car": None,
        "storage_warning": _photo_storage_missing(),
    })


@staff_only
def dash_car_edit(request, pk):
    car = get_object_or_404(Car, pk=pk)
    form = CarForm(request.POST or None, request.FILES or None, instance=car)
    if request.method == "POST" and form.is_valid():
        _save_car(form)
        messages.success(request, f"{car.name} was saved.")
        return redirect("dash_car_edit", pk=car.pk)
    return render(request, "dashboard/car_form.html", {
        "nav": "cars", "form": form, "car": car, "images": car.images.all(),
        "storage_warning": _photo_storage_missing(),
    })


@staff_only
@require_POST
def dash_car_image_delete(request, pk, image_pk):
    image = get_object_or_404(CarImage, pk=image_pk, car_id=pk)
    image.delete()
    messages.success(request, "Photo removed.")
    return redirect("dash_car_edit", pk=pk)


# ---- Bookings ----

BOOKING_FILTERS = [
    ("all", "All"),
    ("upcoming", "Upcoming"),
    ("pending_payment", "Pending payment"),
    ("confirmed", "Confirmed"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
    ("needs_refund", "Needs refund"),
]

# action -> (allowed current statuses, new status or None, success message)
ACTIONS = {
    "complete": ({Booking.CONFIRMED}, Booking.COMPLETED, "Booking marked as completed."),
    "cancel": ({Booking.PENDING_PAYMENT, Booking.CONFIRMED, Booking.NEEDS_REFUND},
               Booking.CANCELLED, "Booking cancelled. The car is free again."),
    "rest_collected": ({Booking.CONFIRMED, Booking.COMPLETED}, None, "Rest amount marked as collected."),
}


@staff_only
def dash_bookings(request):
    expire_stale_holds()
    current = request.GET.get("status", "all")
    qs = Booking.objects.select_related("car", "customer")
    if current == "upcoming":
        qs = qs.filter(status=Booking.CONFIRMED, start__gte=timezone.now()).order_by("start")
    elif current in dict(Booking.STATUS_CHOICES):
        qs = qs.filter(status=current)
    else:
        current = "all"
    return render(request, "dashboard/bookings.html", {
        "nav": "bookings", "bookings": qs, "filters": BOOKING_FILTERS, "current": current,
    })


@staff_only
def dash_booking_detail(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("car", "customer"), pk=pk)
    customer = booking.customer
    profile = getattr(customer, "profile", None)
    s = booking.status
    return render(request, "dashboard/booking_detail.html", {
        "nav": "bookings",
        "booking": booking,
        "customer_name": customer.get_full_name() or customer.get_username(),
        "customer_phone": profile.phone if profile else "",
        "payments": booking.payments.all(),
        "can_complete": s in ACTIONS["complete"][0],
        "can_cancel": s in ACTIONS["cancel"][0],
        "can_collect": s in ACTIONS["rest_collected"][0] and not booking.rest_collected,
    })


@staff_only
@require_POST
def dash_booking_action(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    allowed, new_status, ok_msg = ACTIONS[action]
    with transaction.atomic():
        booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk)
        if booking.status not in allowed:
            messages.error(
                request,
                f"That action is not possible: this booking is {booking.get_status_display().lower()}.",
            )
        elif new_status:
            booking.status = new_status
            booking.save(update_fields=["status"])
            messages.success(request, ok_msg)
        else:
            booking.rest_collected = True
            booking.save(update_fields=["rest_collected"])
            messages.success(request, ok_msg)
    return redirect("dash_booking_detail", pk=pk)


# ---- Blocked periods ----

@staff_only
def dash_blocks(request):
    form = BlockedPeriodForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Blocked period added.")
        return redirect("dash_blocks")
    blocks = BlockedPeriod.objects.filter(end__gte=timezone.now()).select_related("car").order_by("start")
    return render(request, "dashboard/blocks.html", {"nav": "blocks", "form": form, "blocks": blocks})


@staff_only
@require_POST
def dash_block_delete(request, pk):
    get_object_or_404(BlockedPeriod, pk=pk).delete()
    messages.success(request, "Blocked period removed.")
    return redirect("dash_blocks")


# ---- Settings ----

@staff_only
def dash_settings(request):
    form = SiteSettingsForm(request.POST or None, instance=SiteSettings.load())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("dash_settings")
    return render(request, "dashboard/settings.html", {
        "nav": "settings", "form": form, "sandbox": SiteSettings.load().ssl_sandbox,
    })
