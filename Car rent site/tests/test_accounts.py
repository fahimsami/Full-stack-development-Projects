import pytest
from django.contrib.auth.models import User
from django.urls import reverse


def payload(**over):
    data = {
        "full_name": "  Rahim Uddin ",
        "phone": "01712345678",
        "email": "Rahim@Example.com",
        "password1": "S3cure-pass-91",
        "password2": "S3cure-pass-91",
    }
    data.update(over)
    return data


@pytest.mark.django_db
def test_signup_creates_user_profile_and_logs_in(client):
    resp = client.post(reverse("signup"), payload())
    assert resp.status_code == 302
    assert resp.url == reverse("home")
    user = User.objects.get(username="rahim@example.com")
    assert user.email == "rahim@example.com"
    assert user.first_name == "Rahim Uddin"
    assert user.profile.phone == "01712345678"
    assert client.session["_auth_user_id"] == str(user.pk)


@pytest.mark.django_db
@pytest.mark.parametrize("raw", ["+8801712345678", "+88 01712-345 678", "01712 345678"])
def test_signup_normalises_phone(client, raw):
    client.post(reverse("signup"), payload(phone=raw))
    assert User.objects.get().profile.phone == "01712345678"


@pytest.mark.django_db
@pytest.mark.parametrize("phone", ["12345", "01012345678", "0171234567"])
def test_signup_invalid_phone(client, phone):
    resp = client.post(reverse("signup"), payload(phone=phone))
    assert resp.status_code == 200
    assert "phone" in resp.context["form"].errors
    assert not User.objects.exists()


@pytest.mark.django_db
def test_signup_duplicate_email_case_insensitive(client):
    client.post(reverse("signup"), payload())
    client.logout()
    resp = client.post(reverse("signup"), payload(email="RAHIM@example.com"))
    assert resp.status_code == 200
    assert "email" in resp.context["form"].errors
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_signup_password_mismatch(client):
    resp = client.post(reverse("signup"), payload(password2="different-pass-1"))
    assert "password2" in resp.context["form"].errors


@pytest.mark.django_db
def test_signup_honours_safe_next_only(client):
    resp = client.post(reverse("signup") + "?next=/cars/", payload())
    assert resp.url == "/cars/"
    client.logout()
    User.objects.all().delete()
    resp = client.post(reverse("signup") + "?next=https://evil.com/", payload())
    assert resp.url == reverse("home")


@pytest.mark.django_db
def test_login_page_renders_with_signup_link(client):
    resp = client.get(reverse("login") + "?next=/cars/")
    assert resp.status_code == 200
    html = resp.content.decode()
    assert "Email" in html
    assert reverse("signup") + "?next=/cars/" in html


@pytest.mark.django_db
def test_login_by_email_case_insensitive(client):
    client.post(reverse("signup"), payload())
    client.logout()
    resp = client.post(
        reverse("login"), {"username": "RAHIM@example.com", "password": "S3cure-pass-91"}
    )
    assert resp.status_code == 302
    assert "_auth_user_id" in client.session


@pytest.mark.django_db
def test_nav_shows_login_signup_then_name_and_logout(client):
    html = client.get(reverse("home")).content.decode()
    assert reverse("login") in html and reverse("signup") in html
    client.post(reverse("signup"), payload())
    html = client.get(reverse("home")).content.decode()
    assert "Rahim Uddin" in html
    assert 'action="%s"' % reverse("logout") in html
    resp = client.post(reverse("logout"))
    assert resp.status_code == 302
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_user_admin_has_profile_inline(admin_client):
    user = User.objects.get(is_superuser=True)
    resp = admin_client.get(reverse("admin:auth_user_change", args=[user.pk]))
    assert "profile-0-phone" in resp.content.decode()


@pytest.mark.django_db
def test_signup_phone_rejects_non_ascii_digits(client):
    resp = client.post(reverse("signup"), payload(phone="০১৭১২৩৪৫৬৭৮"))
    assert resp.status_code == 200
    assert "phone" in resp.context["form"].errors
    assert not User.objects.exists()


@pytest.mark.django_db
def test_signup_race_on_email_rerenders_form_not_500(client, monkeypatch):
    from django.db import IntegrityError

    def boom(*args, **kwargs):
        raise IntegrityError("UNIQUE constraint failed: auth_user.username")

    monkeypatch.setattr(User.objects, "create_user", boom)
    resp = client.post(reverse("signup"), payload())
    assert resp.status_code == 200
    assert "email" in resp.context["form"].errors
    assert "_auth_user_id" not in client.session
