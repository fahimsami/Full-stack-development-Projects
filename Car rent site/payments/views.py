import logging
from decimal import Decimal
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from bookings.availability import expire_stale_holds
from bookings.models import Booking

from . import sslcommerz
from .models import Payment
from .services import PaymentValidationError, abandon_payment, confirm_payment

logger = logging.getLogger(__name__)
MIN_ONLINE_ADVANCE = Decimal("10")
VALID_STATUSES = ("VALID", "VALIDATED")


@login_required
def payment_start(request, booking_id):
    expire_stale_holds()
    booking = get_object_or_404(Booking, pk=booking_id, customer=request.user)
    live = booking.hold_expires_at is not None and booking.hold_expires_at > timezone.now()
    if booking.status != Booking.PENDING_PAYMENT or not live:
        messages.error(request, "This booking can no longer be paid. Please make a new booking.")
        return redirect("booking_detail", pk=booking.pk)

    if booking.payments.filter(status=Payment.PAID).exists():
        messages.info(request, "This booking has already been paid.")
        return redirect("booking_detail", pk=booking.pk)
    if booking.advance < MIN_ONLINE_ADVANCE:
        messages.error(
            request, "Advance amount is too small for online payment, please contact us."
        )
        return redirect("booking_detail", pk=booking.pk)

    payment = Payment.objects.create(
        booking=booking,
        tran_id=f"{booking.code}-{uuid4().hex[:10]}",
        amount=booking.advance,
    )
    try:
        url = sslcommerz.init_session(booking, payment, request)
    except sslcommerz.GatewayError:
        payment.status = Payment.FAILED
        payment.save(update_fields=["status"])
        messages.error(request, "We could not reach the payment gateway. Please try again in a moment.")
        return redirect("booking_detail", pk=booking.pk)
    return redirect(url)


def _result(payment):
    return redirect("payment_result", tran_id=payment.tran_id)


# The gateway posts back cross-site, so the session cookie is not sent: these
# callbacks cannot require login and identify the payment by tran_id only.
@csrf_exempt
@require_POST
def payment_success(request):
    tran_id = request.POST.get("tran_id", "")
    val_id = request.POST.get("val_id", "")
    payment = get_object_or_404(Payment, tran_id=tran_id)
    if not val_id:
        return HttpResponseBadRequest("Missing val_id")
    try:
        confirm_payment(tran_id, val_id)
    except PaymentValidationError:
        logger.warning("Success callback for %s failed validation", tran_id)
    except sslcommerz.GatewayError:
        # payment stays "initiated"; the IPN may still settle it
        logger.warning("Success callback for %s: gateway error during validation", tran_id)
    return _result(payment)


@csrf_exempt
@require_POST
def payment_fail(request):
    payment = get_object_or_404(Payment, tran_id=request.POST.get("tran_id", ""))
    return _result(abandon_payment(payment.tran_id, Payment.FAILED))


@csrf_exempt
@require_POST
def payment_cancel(request):
    payment = get_object_or_404(Payment, tran_id=request.POST.get("tran_id", ""))
    return _result(abandon_payment(payment.tran_id, Payment.CANCELLED))


@csrf_exempt
@require_POST
def payment_ipn(request):
    tran_id = request.POST.get("tran_id", "")
    val_id = request.POST.get("val_id", "")
    if not tran_id or not val_id or not Payment.objects.filter(tran_id=tran_id).exists():
        return HttpResponse("Bad request", status=400)
    if request.POST.get("status") not in VALID_STATUSES:
        return HttpResponse("OK")
    try:
        confirm_payment(tran_id, val_id)
    except PaymentValidationError:
        logger.warning("IPN for %s failed validation", tran_id)
    except sslcommerz.GatewayError:
        logger.warning("IPN for %s: gateway error during validation", tran_id)
        return HttpResponse("Try again", status=503)
    return HttpResponse("OK")


@login_required
def payment_result(request, tran_id):
    payment = Payment.objects.select_related("booking__car").filter(tran_id=tran_id).first()
    if payment is None or payment.booking.customer_id != request.user.pk:
        raise Http404
    template = {
        Payment.PAID: "payments/success.html",
        Payment.CANCELLED: "payments/cancelled.html",
    }.get(payment.status, "payments/failed.html")
    return render(request, template, {"payment": payment, "booking": payment.booking})
