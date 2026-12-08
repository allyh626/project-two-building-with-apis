import json
from pathlib import Path

import pytest
import responses
from django.contrib.auth import get_user_model

FIXTURES_DIR = Path(__file__).resolve().parent / "games" / "tests" / "fixtures"


def load_fixture(name):
    """Return a sample provider payload stored in games/tests/fixtures/."""
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fake_http():
    """Fake every outgoing HTTP call. A request no test registered fails with ConnectionError,
    so the suite can never reach a real provider."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture(autouse=True)
def no_itad_key(settings):
    """Tests run as if no ITAD key were configured, whatever the local .env says. Tests that
    need ITAD set settings.ITAD_API_KEY themselves."""
    settings.ITAD_API_KEY = ""


@pytest.fixture
def logged_in_client(client, db):
    user = get_user_model().objects.create_user(username="player", password="a-Strong-pass-123")
    client.force_login(user)
    return client
