from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
import requests
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from cars.models import Car
from core.models import SiteSettings
from payments.models import Payment
from payments.services import PaymentValidationError, confirm_payment


@pytest.fixture
def car(db):
    return Car.objects.create(
        name="Axio", brand="Toyota", model_year=2018,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(
        username="u1", password="pw12345!", email="cust@example.com", first_name="Rahim"
    )


@pytest.fixture
def logged(client, user):
    client.force_login(user)
    return client


def make_booking(user, car, **kw):
    start = timezone.now() + timedelta(days=3)
    defaults = dict(
        customer=user, car=car, start=start, end=start + timedelta(hours=5),
        pickup_location="Dhanmondi", destination="Sylhet",
        rent=Decimal("2500"), total=Decimal("2500"), advance=Decimal("750"),
        status=Booking.PENDING_PAYMENT,
        hold_expires_at=timezone.now() + timedelta(minutes=10),
    )
    defaults.update(kw)
    return Booking.objects.create(**defaults)


def make_payment(booking, tran_id="BK000001-abc", **kw):
    return Payment.objects.create(booking=booking, tran_id=tran_id, amount=booking.advance, **kw)


def valid_response(payment, **kw):
    data = {
        "status": "VALID", "tran_id": payment.tran_id, "amount": str(payment.amount),
        "currency_type": "BDT",
    }
    data.update(kw)
    return data


def mock_get(data):
    resp = MagicMock()
    resp.json.return_value = data
    return patch("payments.sslcommerz.requests.get", return_value=resp)


def mock_post(data):
    resp = MagicMock()
    resp.json.return_value = data
    return patch("payments.sslcommerz.requests.post", return_value=resp)


def callback(client, name, payment, **extra):
    return client.post(reverse(name), {"tran_id": payment.tran_id, "val_id": "V1", **extra})


# ---- start ----

def test_start_redirects_to_gateway_and_creates_initiated_payment(logged, user, car):
    SiteSettings.load()
    b = make_booking(user, car)
    with mock_post({"status": "SUCCESS", "GatewayPageURL": "https://gw.example/pay"}) as post:
        r = logged.get(reverse("payment_start", args=[b.pk]))
    assert r.status_code == 302
    assert r["Location"] == "https://gw.example/pay"
    p = Payment.objects.get()
    assert p.status == Payment.INITIATED
    assert p.amount == Decimal("750.00")
    assert p.tran_id.startswith(b.code + "-")
    args, kwargs = post.call_args
    assert args[0].startswith("https://sandbox.sslcommerz.com/gwprocess/v4/api.php")
    sent = kwargs["data"]
    assert kwargs["timeout"] == 20
    assert sent["total_amount"] == "750.00" and sent["currency"] == "BDT"
    assert sent["tran_id"] == p.tran_id
    assert sent["success_url"] == "http://testserver" + reverse("payment_success")
    assert sent["ipn_url"] == "http://testserver" + reverse("payment_ipn")
    assert sent["cus_name"] == "Rahim" and sent["product_category"] == "Car Rental"


def test_start_uses_live_url_when_not_sandbox(logged, user, car):
    s = SiteSettings.load()
    s.ssl_sandbox = False
    s.save()
    b = make_booking(user, car)
    with mock_post({"status": "SUCCESS", "GatewayPageURL": "https://gw.example/pay"}) as post:
        logged.get(reverse("payment_start", args=[b.pk]))
    assert post.call_args[0][0].startswith("https://securepay.sslcommerz.com/")


def test_each_start_creates_new_payment_row(logged, user, car):
    b = make_booking(user, car)
    with mock_post({"status": "SUCCESS", "GatewayPageURL": "https://gw.example/pay"}):
        logged.get(reverse("payment_start", args=[b.pk]))
        logged.get(reverse("payment_start", args=[b.pk]))
    assert Payment.objects.count() == 2


def test_start_gateway_failure_shows_message_not_500(logged, user, car):
    b = make_booking(user, car)
    with mock_post({"status": "FAILED", "failedreason": "bad"}):
        r = logged.get(reverse("payment_start", args=[b.pk]), follow=True)
    assert r.redirect_chain[-1][0] == reverse("booking_detail", args=[b.pk])
    assert "could not reach the payment gateway" in r.content.decode()
    assert Payment.objects.get().status == Payment.FAILED


def test_start_network_error_wrapped_and_hides_password(logged, user, car):
    b = make_booking(user, car)
    with patch("payments.sslcommerz.requests.post",
               side_effect=requests.ConnectionError("boom qwerty")):
        r = logged.get(reverse("payment_start", args=[b.pk]), follow=True)
    assert r.status_code == 200
    assert "qwerty" not in r.content.decode()


def test_start_anonymous_redirects_to_login(client, user, car):
    b = make_booking(user, car)
    r = client.get(reverse("payment_start", args=[b.pk]))
    assert r.status_code == 302 and r["Location"].startswith(reverse("login"))


def test_start_other_users_booking_404(client, user, car):
    b = make_booking(user, car)
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    client.force_login(other)
    assert client.get(reverse("payment_start", args=[b.pk])).status_code == 404
    assert Payment.objects.count() == 0


@pytest.mark.parametrize("kw", [
    {"status": Booking.CONFIRMED},
    {"hold_expires_at": None},
])
def test_start_only_pending_with_live_hold(logged, user, car, kw):
    b = make_booking(user, car, **kw)
    with mock_post({"status": "SUCCESS", "GatewayPageURL": "x"}) as post:
        r = logged.get(reverse("payment_start", args=[b.pk]))
    assert r["Location"] == reverse("booking_detail", args=[b.pk])
    assert not post.called and Payment.objects.count() == 0


def test_start_expired_hold_redirects(logged, user, car):
    b = make_booking(user, car, hold_expires_at=timezone.now() - timedelta(minutes=1))
    with mock_post({"status": "SUCCESS", "GatewayPageURL": "x"}) as post:
        r = logged.get(reverse("payment_start", args=[b.pk]))
    assert r["Location"] == reverse("booking_detail", args=[b.pk])
    assert not post.called


# ---- success ----

def test_success_confirms_booking_without_login(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p)) as get, django_capture_on_commit_callbacks(execute=True):
        r = callback(client, "payment_success", p)  # anonymous client: no session cookie
    assert r.status_code == 302 and r["Location"] == reverse("payment_result", args=[p.tran_id])
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.CONFIRMED
    assert p.status == Payment.PAID and p.val_id == "V1" and p.paid_at and p.raw["status"] == "VALID"
    assert get.call_args.kwargs["params"]["val_id"] == "V1"
    assert get.call_args.kwargs["timeout"] == 20
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["cust@example.com"]
    assert b.code in mail.outbox[0].body and "Sylhet" in mail.outbox[0].body


def test_success_emails_owner_too(client, user, car, django_capture_on_commit_callbacks):
    s = SiteSettings.load(); s.email = "owner@example.com"; s.save()
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p)), django_capture_on_commit_callbacks(execute=True):
        callback(client, "payment_success", p)
    assert sorted(m.to[0] for m in mail.outbox) == ["cust@example.com", "owner@example.com"]


def test_success_twice_confirms_once_and_one_email(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p)) as get:
        with django_capture_on_commit_callbacks(execute=True):
            callback(client, "payment_success", p)
        n = len(mail.outbox)
        with django_capture_on_commit_callbacks(execute=True):
            callback(client, "payment_success", p)
            callback(client, "payment_ipn", p, status="VALID")
    assert n == 1 and len(mail.outbox) == 1
    assert get.call_count == 1  # already-paid short-circuits, no second gateway call
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


@pytest.mark.parametrize("override", [
    {"amount": "100.00"},
    {"status": "FAILED"},
    {"tran_id": "someone-else"},
    {"currency_type": "USD"},
    {"amount": "garbage"},
])
def test_invalid_validation_does_not_confirm(client, user, car, override, django_capture_on_commit_callbacks):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p, **override)), django_capture_on_commit_callbacks(execute=True):
        r = callback(client, "payment_success", p)
    assert r.status_code == 302
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.PENDING_PAYMENT
    assert p.status == Payment.FAILED and p.raw
    assert len(mail.outbox) == 0


def test_confirm_payment_raises_on_mismatch(user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p, amount="1.00")):
        with pytest.raises(PaymentValidationError):
            confirm_payment(p.tran_id, "V1")
    p.refresh_from_db()
    assert p.status == Payment.FAILED  # persisted despite the exception


def test_gateway_error_during_validation_leaves_payment_initiated(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    with patch("payments.sslcommerz.requests.get", side_effect=requests.Timeout("t")):
        r = callback(client, "payment_success", p)
    assert r.status_code == 302
    p.refresh_from_db(); b.refresh_from_db()
    assert p.status == Payment.INITIATED and b.status == Booking.PENDING_PAYMENT


def test_success_unknown_tran_id_404_and_missing_val_id_400(client, user, car):
    assert client.post(reverse("payment_success"), {"tran_id": "nope", "val_id": "V"}).status_code == 404
    p = make_payment(make_booking(user, car))
    assert client.post(reverse("payment_success"), {"tran_id": p.tran_id}).status_code == 400


def test_callbacks_reject_get(client):
    for name in ("payment_success", "payment_fail", "payment_cancel", "payment_ipn"):
        assert client.get(reverse(name)).status_code == 405


def test_callbacks_csrf_exempt(user, car):
    from django.test import Client
    c = Client(enforce_csrf_checks=True)
    p = make_payment(make_booking(user, car))
    assert c.post(reverse("payment_cancel"), {"tran_id": p.tran_id}).status_code == 302


# ---- hold expiry / refund ----

def test_expired_hold_slot_taken_needs_refund(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car, status=Booking.EXPIRED,
                     hold_expires_at=timezone.now() - timedelta(minutes=5))
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    make_booking(other, car, start=b.start, end=b.end, status=Booking.CONFIRMED, hold_expires_at=None)
    p = make_payment(b)
    with mock_get(valid_response(p)), django_capture_on_commit_callbacks(execute=True):
        callback(client, "payment_success", p)
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.NEEDS_REFUND
    assert p.status == Payment.PAID
    assert len(mail.outbox) == 0


def test_expired_hold_slot_free_confirms(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car, status=Booking.EXPIRED,
                     hold_expires_at=timezone.now() - timedelta(minutes=5))
    p = make_payment(b)
    with mock_get(valid_response(p)), django_capture_on_commit_callbacks(execute=True):
        callback(client, "payment_success", p)
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED
    assert len(mail.outbox) == 1


def test_pending_stale_hold_slot_free_confirms(user, car):
    b = make_booking(user, car, hold_expires_at=timezone.now() - timedelta(minutes=5))
    p = make_payment(b)
    with mock_get(valid_response(p)):
        confirm_payment(p.tran_id, "V1")
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


# ---- fail / cancel ----

def test_fail_cancels_booking_and_marks_payment(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    r = client.post(reverse("payment_fail"), {"tran_id": p.tran_id})
    assert r["Location"] == reverse("payment_result", args=[p.tran_id])
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.CANCELLED and p.status == Payment.FAILED


def test_cancel_cancels_booking_and_marks_payment(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    client.post(reverse("payment_cancel"), {"tran_id": p.tran_id})
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.CANCELLED and p.status == Payment.CANCELLED


def test_fail_never_touches_confirmed_booking_or_paid_payment(client, user, car):
    b = make_booking(user, car, status=Booking.CONFIRMED)
    p = make_payment(b, status=Payment.PAID)
    client.post(reverse("payment_fail"), {"tran_id": p.tran_id})
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.CONFIRMED and p.status == Payment.PAID


def test_fail_stale_attempt_does_not_touch_confirmed_booking(client, user, car):
    b = make_booking(user, car, status=Booking.CONFIRMED)
    p = make_payment(b)  # an abandoned second attempt
    client.post(reverse("payment_cancel"), {"tran_id": p.tran_id})
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


# ---- IPN ----

def test_ipn_confirms_and_returns_ok(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p)), django_capture_on_commit_callbacks(execute=True):
        r = callback(client, "payment_ipn", p, status="VALID")
    assert r.status_code == 200 and r.content == b"OK"
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED
    assert len(mail.outbox) == 1


def test_ipn_bad_input_400(client, user, car):
    p = make_payment(make_booking(user, car))
    assert client.post(reverse("payment_ipn"), {}).status_code == 400
    assert client.post(reverse("payment_ipn"), {"tran_id": "nope", "val_id": "V"}).status_code == 400
    assert client.post(reverse("payment_ipn"), {"tran_id": p.tran_id}).status_code == 400


def test_ipn_non_valid_status_ignored(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get(valid_response(p)) as get:
        r = callback(client, "payment_ipn", p, status="FAILED")
    assert r.status_code == 200 and not get.called
    b.refresh_from_db()
    assert b.status == Booking.PENDING_PAYMENT


def test_ipn_forged_valid_is_rejected_by_validation(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    with mock_get({"status": "INVALID_TRANSACTION"}):
        r = callback(client, "payment_ipn", p, status="VALID")
    assert r.status_code == 200
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.PENDING_PAYMENT and p.status == Payment.FAILED


# ---- result page ----

@pytest.mark.parametrize("pay_status,booking_status,text", [
    (Payment.PAID, Booking.CONFIRMED, "Booking confirmed"),
    (Payment.PAID, Booking.NEEDS_REFUND, "refund"),
    (Payment.FAILED, Booking.CANCELLED, "Payment failed"),
    (Payment.CANCELLED, Booking.CANCELLED, "Payment cancelled"),
    (Payment.INITIATED, Booking.PENDING_PAYMENT, "verifying"),
])
def test_result_page_states(logged, user, car, pay_status, booking_status, text):
    b = make_booking(user, car, status=booking_status)
    p = make_payment(b, status=pay_status)
    r = logged.get(reverse("payment_result", args=[p.tran_id]))
    assert r.status_code == 200 and text in r.content.decode()


def test_result_owner_only(client, user, car):
    p = make_payment(make_booking(user, car))
    assert client.get(reverse("payment_result", args=[p.tran_id])).status_code == 302
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    client.force_login(other)
    assert client.get(reverse("payment_result", args=[p.tran_id])).status_code == 404
    assert client.get(reverse("payment_result", args=["nope"])).status_code == 404


# ---- review fixes ----

def test_gateway_error_on_success_is_logged(client, user, car, caplog):
    p = make_payment(make_booking(user, car))
    with patch("payments.sslcommerz.requests.get", side_effect=requests.Timeout("secret qwerty")):
        with caplog.at_level("WARNING", logger="payments"):
            callback(client, "payment_success", p)
    assert p.tran_id in caplog.text and "gateway error" in caplog.text
    assert "qwerty" not in caplog.text


def test_invalid_validation_is_logged(client, user, car, caplog):
    p = make_payment(make_booking(user, car))
    with mock_get(valid_response(p, amount="1.00")), caplog.at_level("WARNING", logger="payments"):
        callback(client, "payment_success", p)
    assert p.tran_id in caplog.text


def test_ipn_gateway_error_returns_503_and_logs(client, user, car, caplog):
    b = make_booking(user, car)
    p = make_payment(b)
    with patch("payments.sslcommerz.requests.get", side_effect=requests.ConnectionError("x")):
        with caplog.at_level("WARNING", logger="payments"):
            r = callback(client, "payment_ipn", p, status="VALID")
    assert r.status_code == 503 and p.tran_id in caplog.text
    p.refresh_from_db(); b.refresh_from_db()
    assert p.status == Payment.INITIATED and b.status == Booking.PENDING_PAYMENT


def test_success_after_cancel_reconfirms_when_slot_free(client, user, car, django_capture_on_commit_callbacks):
    b = make_booking(user, car)
    p = make_payment(b)
    client.post(reverse("payment_cancel"), {"tran_id": p.tran_id})
    b.refresh_from_db()
    assert b.status == Booking.CANCELLED
    with mock_get(valid_response(p)), django_capture_on_commit_callbacks(execute=True):
        callback(client, "payment_success", p)
    b.refresh_from_db(); p.refresh_from_db()
    assert b.status == Booking.CONFIRMED and p.status == Payment.PAID
    assert len(mail.outbox) == 1


def test_success_after_cancel_needs_refund_when_slot_taken(client, user, car):
    b = make_booking(user, car)
    p = make_payment(b)
    client.post(reverse("payment_cancel"), {"tran_id": p.tran_id})
    other = get_user_model().objects.create_user(username="u2", password="pw12345!")
    make_booking(other, car, start=b.start, end=b.end, status=Booking.CONFIRMED, hold_expires_at=None)
    with mock_get(valid_response(p)):
        callback(client, "payment_success", p)
    b.refresh_from_db()
    assert b.status == Booking.NEEDS_REFUND


def test_late_confirm_locks_car_row(user, car):
    b = make_booking(user, car, status=Booking.EXPIRED)
    p = make_payment(b)
    with patch("payments.services.Car.objects.select_for_update") as sfu:
        sfu.return_value.get.return_value = car
        with mock_get(valid_response(p)):
            confirm_payment(p.tran_id, "V1")
    sfu.return_value.get.assert_called_once_with(pk=car.pk)


def test_double_payment_on_confirmed_booking_warns(user, car, caplog):
    b = make_booking(user, car, status=Booking.CONFIRMED)
    p = make_payment(b, tran_id="BK-second")
    with mock_get(valid_response(p)), caplog.at_level("WARNING", logger="payments"):
        confirm_payment(p.tran_id, "V2")
    assert b.code in caplog.text and "BK-second" in caplog.text
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


def test_start_refuses_when_already_paid(logged, user, car):
    b = make_booking(user, car)
    make_payment(b, status=Payment.PAID)
    with patch("payments.views.sslcommerz.init_session") as init:
        r = logged.get(reverse("payment_start", args=[b.pk]), follow=True)
    init.assert_not_called()
    assert r.redirect_chain[-1][0] == reverse("booking_detail", args=[b.pk])
    assert "already been paid" in r.content.decode()
    assert Payment.objects.filter(booking=b).count() == 1


def test_start_refuses_tiny_advance(logged, user, car):
    b = make_booking(user, car, advance=Decimal("5"))
    with patch("payments.views.sslcommerz.init_session") as init:
        r = logged.get(reverse("payment_start", args=[b.pk]), follow=True)
    init.assert_not_called()
    assert r.redirect_chain[-1][0] == reverse("booking_detail", args=[b.pk])
    assert "too small for online payment" in r.content.decode()
    assert Payment.objects.count() == 0


def test_customer_pages_show_paid_amount_and_receipt(logged, user, car):
    b = make_booking(user, car, status=Booking.NEEDS_REFUND, hold_expires_at=None)
    Payment.objects.create(
        booking=b, tran_id="BK-RECEIPT-1", amount=Decimal("750"), status=Payment.PAID,
        paid_at=timezone.now(),
    )
    assert b.amount_paid == Decimal("750")
    listing = logged.get(reverse("my_bookings")).content.decode()
    assert "Paid so far" in listing and "750" in listing
    detail = logged.get(reverse("booking_detail", args=[b.pk])).content.decode()
    assert "BK-RECEIPT-1" in detail and "Paid so far" in detail and "Paid" in detail
    assert "Needs refund" in detail


def test_amount_paid_zero_without_paid_payments(user, car):
    b = make_booking(user, car)
    make_payment(b, status=Payment.FAILED)
    assert b.amount_paid == Decimal("0")
