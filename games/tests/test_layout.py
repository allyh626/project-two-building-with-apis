import re
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse

PROJECT_ROOT = Path(settings.BASE_DIR)


@pytest.fixture
def logged_in_client(client, db):
    user = get_user_model().objects.create_user(username="player", password="a-Strong-pass-123")
    client.force_login(user)
    return client


@pytest.mark.parametrize("name", ["games:my_games", "games:browse"])
def test_app_pages_use_local_css_and_no_external_assets(logged_in_client, name):
    html = logged_in_client.get(reverse(name)).content.decode()

    assert '<link rel="stylesheet" href="/static/css/app.css">' in html
    # No stylesheet or script is loaded from another host.
    external = re.findall(r'<(?:link|script)[^>]+(?:href|src)="(?:https?:)?//[^"]+"', html)
    assert external == []


def test_layout_has_nav_logout_form_and_provider_credits(logged_in_client):
    html = logged_in_client.get(reverse("games:my_games")).content.decode()

    assert reverse("games:browse") in html
    assert f'<form method="post" action="{reverse("logout")}">' in html
    assert "https://www.cheapshark.com/" in html
    assert "https://isthereanydeal.com/" in html


def test_compiled_css_exists_with_daisyui_components():
    css = (PROJECT_ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")

    for component in ("navbar", "btn-primary", "alert-success", "alert-error"):
        assert component in css


def test_env_example_lists_every_setting_with_blank_values():
    lines = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    settings_lines = [line for line in lines if line and not line.startswith("#")]

    names = {line.split("=", 1)[0] for line in settings_lines}
    assert names == {"SECRET_KEY", "DEBUG", "ITAD_API_KEY", "CONTACT_EMAIL"}
    assert all(line.endswith("=") for line in settings_lines)
