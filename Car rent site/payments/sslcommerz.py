import requests
from django.urls import reverse

from core.models import SiteSettings

TIMEOUT = 20
SANDBOX = "https://sandbox.sslcommerz.com"
LIVE = "https://securepay.sslcommerz.com"


class GatewayError(Exception):
    pass


def _base(site):
    return SANDBOX if site.ssl_sandbox else LIVE


def init_session(booking, payment, request) -> str:
    """Create an SSLCommerz session and return the hosted GatewayPageURL."""
    site = SiteSettings.load()
    user = booking.customer
    phone = getattr(getattr(user, "profile", None), "phone", "") or ""
    data = {
        "store_id": site.ssl_store_id,
        "store_passwd": site.ssl_store_password,
        "total_amount": f"{payment.amount:.2f}",
        "currency": "BDT",
        "tran_id": payment.tran_id,
        "success_url": request.build_absolute_uri(reverse("payment_success")),
        "fail_url": request.build_absolute_uri(reverse("payment_fail")),
        "cancel_url": request.build_absolute_uri(reverse("payment_cancel")),
        "ipn_url": request.build_absolute_uri(reverse("payment_ipn")),
        "cus_name": user.first_name or user.get_username(),
        "cus_email": user.email or site.email or "noreply@example.com",
        "cus_phone": phone or site.phone or "01700000000",
        "cus_add1": booking.pickup_location or "Dhaka",
        "cus_city": "Dhaka",
        "cus_country": "Bangladesh",
        "shipping_method": "NO",
        "product_name": f"{booking.car.name} rental {booking.code}",
        "product_category": "Car Rental",
        "product_profile": "general",
    }
    try:
        resp = requests.post(f"{_base(site)}/gwprocess/v4/api.php", data=data, timeout=TIMEOUT)
        resp.raise_for_status()
        body = resp.json()
    except (requests.RequestException, ValueError):
        # Deliberately generic: request errors can embed credentials.
        raise GatewayError("Could not reach the payment gateway.") from None
    if not isinstance(body, dict) or body.get("status") != "SUCCESS" or not body.get("GatewayPageURL"):
        raise GatewayError("The payment gateway rejected the payment session.")
    return body["GatewayPageURL"]


def validate(val_id) -> dict:
    site = SiteSettings.load()
    params = {
        "val_id": val_id,
        "store_id": site.ssl_store_id,
        "store_passwd": site.ssl_store_password,
        "format": "json",
    }
    try:
        resp = requests.get(
            f"{_base(site)}/validator/api/validationserverAPI.php", params=params, timeout=TIMEOUT
        )
        resp.raise_for_status()
        body = resp.json()
    except (requests.RequestException, ValueError):
        raise GatewayError("Could not validate the payment with the gateway.") from None
    if not isinstance(body, dict):
        raise GatewayError("Unexpected response from the payment gateway.")
    return body
