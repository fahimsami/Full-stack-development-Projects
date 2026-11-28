import logging

from django.core.mail import send_mail
from django.utils import timezone

from core.models import SiteSettings

logger = logging.getLogger(__name__)


def _fmt(dt):
    return timezone.localtime(dt).strftime("%a, %d %b %Y, %H:%M")


def send_confirmation(booking):
    site = SiteSettings.load()
    body = (
        f"Booking {booking.code} is confirmed.\n\n"
        f"Car: {booking.car.name}\n"
        f"Start: {_fmt(booking.start)}\n"
        f"End: {_fmt(booking.end)}\n"
        f"Pickup: {booking.pickup_location}\n"
        f"Destination: {booking.destination}\n"
        f"Total: BDT {booking.total:,.2f}\n"
        f"Advance paid: BDT {booking.advance:,.2f}\n"
        f"Due later: BDT {booking.due_later:,.2f}\n"
    )
    sender = site.email or None
    subject = f"Booking {booking.code} confirmed - {site.business_name}"
    messages = []
    if booking.customer.email:
        messages.append((subject, body, [booking.customer.email]))
    if site.email:
        owner_body = f"Customer: {booking.customer.get_username()}\n\n{body}"
        messages.append((f"New booking {booking.code}", owner_body, [site.email]))
    for subj, text, to in messages:
        # A mail failure must never undo a confirmed payment.
        try:
            send_mail(subj, text, sender, to)
        except Exception:
            logger.exception("Could not send email for booking %s", booking.code)
