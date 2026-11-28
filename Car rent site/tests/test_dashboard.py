import base64
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from bookings.availability import is_available
from bookings.models import Booking
from cars.models import BlockedPeriod, Car
from core.models import SiteSettings
from payments.models import Payment

TZ = ZoneInfo("Asia/Dhaka")
User = get_user_model()

GIF = base64.b64decode("R0lGODlhAQABAIAAAP///wAAACwAAAAAAQABAAACAkQBADs=")


def img(name="a.gif"):
    return SimpleUploadedFile(name, GIF, content_type="image/gif")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def car(db):
    return Car.objects.create(
        name="Axio", brand="Toyota", model_year=2018,
        hourly_rate=Decimal("500"), daily_rate=Decimal("4000"),
    )


@pytest.fixture
def customer(db):
    return User.objects.create_user(username="c@x.com", email="c@x.com", password="pw12345!")


@pytest.fixture
def staff(db):
    return User.objects.create_user(username="boss", password="pw12345!", is_staff=True)


@pytest.fixture
def sclient(client, staff):
    client.force_login(staff)
    return client


def make_booking(car, customer, status=Booking.CONFIRMED, days=3, hours=5):
    start = (timezone.now() + timedelta(days=days)).replace(minute=0, second=0, microsecond=0)
    return Booking.objects.create(
        customer=customer, car=car, start=start, end=start + timedelta(hours=hours),
        rent=Decimal("2500"), total=Decimal("2500"), advance=Decimal("750"), status=status,
    )


ALL_URLS = ["dash_home", "dash_cars", "dash_car_add", "dash_bookings", "dash_blocks", "dash_settings"]


@pytest.mark.parametrize("name", ALL_URLS)
def test_anonymous_and_customer_redirected(client, customer, name):
    url = reverse(name)
    r = client.get(url)
    assert r.status_code == 302 and reverse("login") in r.url
    client.force_login(customer)
    r = client.get(url)
    assert r.status_code == 302 and reverse("login") in r.url


@pytest.mark.parametrize("name", ALL_URLS)
def test_staff_pages_ok(sclient, name):
    assert sclient.get(reverse(name)).status_code == 200


def test_home_shows_cards_and_refund_alert(sclient, car, customer):
    b = make_booking(car, customer, status=Booking.NEEDS_REFUND)
    ok = make_booking(car, customer, days=2)
    Payment.objects.create(booking=ok, tran_id="T1", amount=Decimal("750"),
                           status=Payment.PAID, paid_at=timezone.now())
    Payment.objects.create(booking=ok, tran_id="T2", amount=Decimal("100"),
                           status=Payment.INITIATED)
    r = sclient.get(reverse("dash_home"))
    assert r.context["advance_month"] == Decimal("750")
    assert b in r.context["refunds"]
    assert ok in r.context["upcoming"]
    assert b"Needs refund" in r.content


def test_nav_dashboard_link_staff_only(client, staff, customer):
    client.force_login(staff)
    assert b"/dashboard/" in client.get(reverse("home")).content
    client.force_login(customer)
    assert b"/dashboard/" not in client.get(reverse("home")).content


def test_add_car_creates_car(sclient):
    r = sclient.post(reverse("dash_car_add"), {
        "name": "Noah", "brand": "Toyota", "model_year": 2019, "seats": 7,
        "has_ac": "on", "fuel_type": "octane", "transmission": "automatic",
        "description": "", "hourly_rate": "600", "daily_rate": "5000", "is_active": "on",
        "main_image": img(),
    })
    assert r.status_code == 302
    c = Car.objects.get(name="Noah")
    assert c.daily_rate == Decimal("5000") and c.main_image


def test_car_rates_must_be_positive(sclient):
    r = sclient.post(reverse("dash_car_add"), {
        "name": "Bad", "brand": "X", "model_year": 2019, "seats": 4,
        "fuel_type": "octane", "transmission": "manual",
        "hourly_rate": "0", "daily_rate": "-5",
    })
    assert r.status_code == 200
    assert not Car.objects.filter(name="Bad").exists()
    assert "hourly_rate" in r.context["form"].errors and "daily_rate" in r.context["form"].errors


def test_edit_car_hide_and_photos(sclient, car):
    url = reverse("dash_car_edit", args=[car.pk])
    base = {"name": "Axio", "brand": "Toyota", "model_year": 2018, "seats": 4,
            "fuel_type": "petrol", "transmission": "automatic",
            "hourly_rate": "500", "daily_rate": "4000"}  # is_active omitted => hidden
    r = sclient.post(url, {**base, "extra_images": [img("1.gif"), img("2.gif")]})
    assert r.status_code == 302
    car.refresh_from_db()
    assert car.is_active is False
    assert car.images.count() == 2
    photo = car.images.first()
    r = sclient.post(reverse("dash_car_image_delete", args=[car.pk, photo.pk]))
    assert r.status_code == 302
    assert car.images.count() == 1
    other = car.images.first()
    sclient.get(reverse("dash_car_image_delete", args=[car.pk, other.pk]))
    assert car.images.count() == 1


def test_cancel_frees_slot(sclient, car, customer):
    b = make_booking(car, customer)
    assert not is_available(car, b.start, b.end)
    r = sclient.post(reverse("dash_booking_action", args=[b.pk, "cancel"]))
    assert r.status_code == 302
    b.refresh_from_db()
    assert b.status == Booking.CANCELLED
    assert is_available(car, b.start, b.end)


def test_get_does_not_change_state(sclient, car, customer):
    b = make_booking(car, customer)
    r = sclient.get(reverse("dash_booking_action", args=[b.pk, "cancel"]))
    assert r.status_code == 405
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


def test_complete_and_invalid_transitions(sclient, car, customer):
    b = make_booking(car, customer)
    sclient.post(reverse("dash_booking_action", args=[b.pk, "complete"]))
    b.refresh_from_db()
    assert b.status == Booking.COMPLETED
    r = sclient.post(reverse("dash_booking_action", args=[b.pk, "cancel"]), follow=True)
    b.refresh_from_db()
    assert b.status == Booking.COMPLETED
    assert any(m.level_tag == "error" for m in r.context["messages"])
    p = make_booking(car, customer, status=Booking.PENDING_PAYMENT, days=9)
    sclient.post(reverse("dash_booking_action", args=[p.pk, "complete"]))
    p.refresh_from_db()
    assert p.status == Booking.PENDING_PAYMENT


def test_rest_collected(sclient, car, customer):
    b = make_booking(car, customer)
    sclient.post(reverse("dash_booking_action", args=[b.pk, "rest_collected"]))
    b.refresh_from_db()
    assert b.rest_collected is True
    p = make_booking(car, customer, status=Booking.PENDING_PAYMENT, days=9)
    sclient.post(reverse("dash_booking_action", args=[p.pk, "rest_collected"]))
    p.refresh_from_db()
    assert p.rest_collected is False


def test_unknown_action_404(sclient, car, customer):
    b = make_booking(car, customer)
    assert sclient.post(reverse("dash_booking_action", args=[b.pk, "nuke"])).status_code == 404


def test_customer_cannot_post_action(client, car, customer):
    b = make_booking(car, customer)
    client.force_login(customer)
    client.post(reverse("dash_booking_action", args=[b.pk, "cancel"]))
    b.refresh_from_db()
    assert b.status == Booking.CONFIRMED


def test_bookings_filter_and_detail(sclient, car, customer):
    conf = make_booking(car, customer)
    make_booking(car, customer, days=-5)
    canc = make_booking(car, customer, status=Booking.CANCELLED, days=20)
    r = sclient.get(reverse("dash_bookings") + "?status=upcoming")
    assert list(r.context["bookings"]) == [conf]
    r = sclient.get(reverse("dash_bookings") + "?status=cancelled")
    assert list(r.context["bookings"]) == [canc]
    r = sclient.get(reverse("dash_bookings"))
    assert len(r.context["bookings"]) == 3
    Payment.objects.create(booking=conf, tran_id="TRX9", amount=Decimal("750"), status=Payment.PAID)
    r = sclient.get(reverse("dash_booking_detail", args=[conf.pk]))
    assert r.status_code == 200
    assert b"TRX9" in r.content and b"c@x.com" in r.content
    assert b"Mark completed" in r.content and b"Cancel booking" in r.content


def test_add_blocked_period_makes_slot_unavailable(sclient, car):
    start = (timezone.now().astimezone(TZ) + timedelta(days=10)).replace(hour=9, minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=6)
    assert is_available(car, start, end)
    r = sclient.post(reverse("dash_blocks"), {
        "car": "", "start": start.strftime("%Y-%m-%dT%H:%M"),
        "end": end.strftime("%Y-%m-%dT%H:%M"), "reason": "Eid",
    })
    assert r.status_code == 302
    assert BlockedPeriod.objects.filter(car__isnull=True, reason="Eid").count() == 1
    assert not is_available(car, start, end)


def test_blocked_period_end_must_be_after_start(sclient, car):
    r = sclient.post(reverse("dash_blocks"), {
        "car": car.pk, "start": "2030-01-02T10:00", "end": "2030-01-02T09:00", "reason": "",
    })
    assert r.status_code == 200
    assert BlockedPeriod.objects.count() == 0


def test_delete_block_post_only(sclient, car):
    now = timezone.now()
    bp = BlockedPeriod.objects.create(car=car, start=now + timedelta(days=2), end=now + timedelta(days=3))
    url = reverse("dash_block_delete", args=[bp.pk])
    sclient.get(url)
    assert BlockedPeriod.objects.count() == 1
    sclient.post(url)
    assert BlockedPeriod.objects.count() == 0


def settings_payload(**kw):
    data = {"business_name": "Biz", "phone": "", "whatsapp": "", "email": "", "address": "", "about": "",
            "advance_percent": 40, "driver_food_per_day": "500", "min_hours": 3, "buffer_hours": 1,
            "hold_minutes": 15, "ssl_store_id": "testbox", "ssl_store_password": "", "ssl_sandbox": "on"}
    data.update(kw)
    return data


def test_settings_update_and_password_kept(sclient, db):
    r = sclient.post(reverse("dash_settings"), settings_payload())
    assert r.status_code == 302
    s = SiteSettings.load()
    assert s.advance_percent == 40
    assert s.ssl_store_password == "qwerty"
    sclient.post(reverse("dash_settings"), settings_payload(ssl_store_password="newpw"))
    assert SiteSettings.load().ssl_store_password == "newpw"


def test_settings_password_not_rendered_and_sandbox_badge(sclient, db):
    r = sclient.get(reverse("dash_settings"))
    assert b"qwerty" not in r.content
    assert b"SANDBOX / TEST MODE" in r.content


@pytest.mark.parametrize("field,value", [("advance_percent", 101), ("advance_percent", 0), ("min_hours", 0), ("hold_minutes", 4)])
def test_settings_validation(sclient, db, field, value):
    r = sclient.post(reverse("dash_settings"), settings_payload(**{field: value}))
    assert r.status_code == 200
    assert field in r.context["form"].errors


def test_booking_detail_driver_food_both_states(sclient, car, customer):
    b = make_booking(car, customer)
    b.driver_food = Decimal("500")
    b.driver_food_by_customer = True
    b.save()
    html = sclient.get(reverse("dash_booking_detail", args=[b.pk])).content.decode()
    assert "Customer paid" in html and "500" in html and "will arrange" not in html
    b.driver_food_by_customer = False
    b.save()
    html = sclient.get(reverse("dash_booking_detail", args=[b.pk])).content.decode()
    assert "Customer will arrange the driver" in html and "Customer paid" not in html


WARNING = b"Photo storage is not configured"


@pytest.mark.parametrize("name,args", [("dash_car_add", []), ("dash_car_edit", "car")])
def test_storage_warning_banner(sclient, car, settings, name, args):
    args = [car.pk] if args == "car" else args
    settings.DEBUG = False
    settings.AWS_STORAGE_BUCKET_NAME = ""
    assert WARNING in sclient.get(reverse(name, args=args)).content
    settings.AWS_STORAGE_BUCKET_NAME = "bucket"
    assert WARNING not in sclient.get(reverse(name, args=args)).content
    settings.DEBUG = True
    settings.AWS_STORAGE_BUCKET_NAME = ""
    assert WARNING not in sclient.get(reverse(name, args=args)).content


def test_home_lists_bookings_paid_twice(sclient, car, customer):
    b = make_booking(car, customer)
    ok = make_booking(car, customer, days=10)
    for i in range(2):
        Payment.objects.create(booking=b, tran_id=f"T{i}", amount=Decimal("750"), status=Payment.PAID)
    Payment.objects.create(booking=ok, tran_id="T9", amount=Decimal("750"), status=Payment.PAID)
    r = sclient.get(reverse("dash_home"))
    assert list(r.context["double_paid"]) == [b]
    assert b"Paid twice" in r.content


def test_home_no_paid_twice_alert_normally(sclient, car, customer):
    make_booking(car, customer)
    assert b"Paid twice" not in sclient.get(reverse("dash_home")).content
