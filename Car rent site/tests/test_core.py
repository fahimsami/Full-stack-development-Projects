import pytest
from django.urls import reverse

from core.models import SiteSettings


@pytest.mark.django_db
def test_site_settings_load_creates_defaults():
    s = SiteSettings.load()
    assert s.pk == 1 and s.advance_percent == 30 and s.ssl_store_id == "testbox"
    assert SiteSettings.load().pk == 1
    assert SiteSettings.objects.count() == 1


@pytest.mark.django_db
def test_home_page_ok(client):
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert SiteSettings.load().business_name in response.content.decode()
