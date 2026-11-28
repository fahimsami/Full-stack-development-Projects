import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from bookings.availability import is_available
from bookings.emails import send_confirmation
from bookings.models import Booking
from cars.models import Car

from . import sslcommerz
from .models import Payment

logger = logging.getLogger(__name__)


class PaymentValidationError(Exception):
    pass


def _is_valid(payment, data) -> bool:
    try:
        return (
            data.get("status") in ("VALID", "VALIDATED")
            and data.get("tran_id") == payment.tran_id
            and Decimal(str(data.get("amount"))) == payment.amount
            and data.get("currency_type", "BDT") == "BDT"
        )
    except (InvalidOperation, TypeError, ValueError):
        return False


def confirm_payment(tran_id, val_id) -> Booking:
    """Validate with SSLCommerz and settle the payment. Idempotent."""
    failed = False
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(tran_id=tran_id)
        booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
        if payment.status == Payment.PAID:
            return booking

        data = sslcommerz.validate(val_id)
        if not _is_valid(payment, data):
            payment.status = Payment.FAILED
            payment.raw = data
            payment.save(update_fields=["status", "raw"])
            failed = True
            logger.warning(
                "Payment %s failed validation (gateway status=%s)", tran_id, data.get("status")
            )
        else:
            payment.status = Payment.PAID
            payment.val_id = val_id
            payment.paid_at = timezone.now()
            payment.raw = data
            payment.save(update_fields=["status", "val_id", "paid_at", "raw"])

            # Same lock create_hold takes, so a late confirm cannot double-book.
            Car.objects.select_for_update().get(pk=booking.car_id)
            if booking.status in (Booking.PENDING_PAYMENT, Booking.EXPIRED, Booking.CANCELLED):
                hold_live = (
                    booking.status == Booking.PENDING_PAYMENT
                    and booking.hold_expires_at is not None
                    and booking.hold_expires_at > timezone.now()
                )
                if hold_live or is_available(
                    booking.car, booking.start, booking.end, exclude_booking_id=booking.pk
                ):
                    booking.status = Booking.CONFIRMED
                    transaction.on_commit(lambda: send_confirmation(booking))
                else:
                    booking.status = Booking.NEEDS_REFUND
                booking.save(update_fields=["status"])
            else:
                logger.warning(
                    "Payment %s paid for booking %s already in status %s; may need a refund",
                    tran_id, booking.code, booking.status,
                )
    if failed:
        raise PaymentValidationError("Payment could not be validated.")
    return booking


def abandon_payment(tran_id, status) -> Payment:
    """Handle fail/cancel callbacks. Never touches a paid payment or a confirmed booking."""
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(tran_id=tran_id)
        if payment.status == Payment.INITIATED:
            payment.status = status
            payment.save(update_fields=["status"])
            Booking.objects.filter(
                pk=payment.booking_id, status=Booking.PENDING_PAYMENT
            ).update(status=Booking.CANCELLED)
    return payment
