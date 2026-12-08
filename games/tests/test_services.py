import pytest
import requests

from conftest import load_fixture
from games import services

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"


def test_requests_send_the_app_user_agent_and_a_10_second_timeout(fake_http, settings):
    settings.CONTACT_EMAIL = ""
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))

    services.search_games("portal")

    request = fake_http.calls[0].request
    assert request.headers["User-Agent"] == "GameWish/0.1"
    assert request.req_kwargs["timeout"] == 10


def test_user_agent_includes_the_contact_email_when_configured(fake_http, settings):
    settings.CONTACT_EMAIL = "someone@example.com"
    fake_http.get(CHEAPSHARK_GAMES_URL, json=[])

    services.search_games("portal")

    assert fake_http.calls[0].request.headers["User-Agent"] == "GameWish/0.1 (someone@example.com)"


def test_search_returns_plain_data_with_decimal_prices(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))

    results = services.search_games("portal")

    assert [r["title"] for r in results] == ["Portal", "Portal 2"]
    assert str(results[0]["cheapest"]) == "9.99"
    assert results[0]["id"] == "82"
    assert results[0]["steam_app_id"] == "400"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("0", "in a moment"),
        ("1", "in 1 second"),
        ("119", "in 119 seconds"),
        ("120", "in 2 minutes"),
        ("150", "in 3 minutes"),
        ("Wed, 21 Oct 2026 07:28:00 GMT", "in a few minutes"),
        (None, "in a few minutes"),
    ],
)
def test_retry_after_is_described_in_plain_words(header, expected):
    assert services.describe_wait(header) == expected


def test_api_error_keeps_the_http_status(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, status=404)

    with pytest.raises(services.ApiError) as excinfo:
        services.search_games("portal")

    assert excinfo.value.status == 404


@pytest.mark.parametrize("thumb", ["javascript:alert(1)", "http://example.com/a.jpg", None, 42])
def test_only_https_thumbnails_are_kept(fake_http, thumb):
    payload = load_fixture("cheapshark_search_portal.json")[:1]
    payload[0]["thumb"] = thumb
    fake_http.get(CHEAPSHARK_GAMES_URL, json=payload)

    assert services.search_games("portal")[0]["thumbnail"] == ""


@pytest.mark.parametrize(
    "bad_result",
    [
        {"gameID": "1", "external": None, "cheapest": "1.00"},
        {"gameID": "1", "external": "   ", "cheapest": "1.00"},
        {"gameID": "1", "external": "Portal", "cheapest": "NaN"},
        {"gameID": "1", "external": "Portal", "cheapest": "Infinity"},
        {"gameID": "1", "external": "Portal", "cheapest": "-1.00"},
        {"gameID": "1", "external": "Portal", "cheapest": "free"},
        "not a dict",
    ],
)
def test_unusable_search_results_are_an_unexpected_format(fake_http, bad_result):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=[bad_result])

    with pytest.raises(services.ApiError, match="unexpected format"):
        services.search_games("portal")


def test_error_reason_from_the_body_is_kept_for_logs(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, status=400, json={"reason_phrase": "Invalid game id"})

    with pytest.raises(services.ApiError) as excinfo:
        services.search_games("portal")

    assert excinfo.value.detail == "Invalid game id"
    assert "Invalid game id" not in str(excinfo.value)


def test_tls_failure_does_not_blame_the_users_internet(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, body=requests.exceptions.SSLError())

    with pytest.raises(services.ApiError) as excinfo:
        services.search_games("portal")

    assert str(excinfo.value) == "Couldn't make a secure connection to CheapShark. Try again later."
