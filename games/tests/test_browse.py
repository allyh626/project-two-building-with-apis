from html import unescape

import pytest
import requests
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from conftest import load_fixture
from games.models import Game, SavedGame

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"

# (how CheapShark fails, the message the user should see)
FAILURES = {
    "timeout": (
        {"body": requests.exceptions.Timeout()},
        "CheapShark took too long to respond (over 10 seconds). Try again in a moment.",
    ),
    "connection": (
        {"body": requests.exceptions.ConnectionError()},
        "Couldn't connect to CheapShark. Check your internet connection and try again.",
    ),
    "rate-limit-with-retry-after": (
        {"status": 429, "headers": {"Retry-After": "30"}},
        "CheapShark is getting too many requests right now. Try again in 30 seconds.",
    ),
    "rate-limit-without-retry-after": (
        {"status": 429},
        "CheapShark is getting too many requests right now. Try again in a few minutes.",
    ),
    "server-error": (
        {"status": 503},
        "CheapShark is having problems on its end (error 503). Try again later.",
    ),
    "rejected": (
        {"status": 400},
        "CheapShark rejected the request (error 400).",
    ),
    "bad-json": (
        {"status": 200, "body": "<html>Service Unavailable</html>"},
        "CheapShark sent a response that couldn't be read. Try again later.",
    ),
    "unexpected-shape-not-a-list": (
        {"status": 200, "json": {"error": "something changed"}},
        "CheapShark sent data in an unexpected format. Try again later.",
    ),
    "unexpected-shape-missing-fields": (
        {"status": 200, "json": [{"gameID": "1210"}]},
        "CheapShark sent data in an unexpected format. Try again later.",
    ),
}


def test_search_shows_a_card_per_result_with_thumbnail_title_and_cheapest_price(
    logged_in_client, fake_http
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))

    response = logged_in_client.get(reverse("games:browse"), {"q": "portal"})

    assert response.status_code == 200
    assert len(fake_http.calls) == 1
    assert fake_http.calls[0].request.params["title"] == "portal"
    html = response.content.decode()
    assert html.count('data-testid="result-card"') == 2
    for title, thumbnail, price in [
        (
            "Portal",
            "https://cdn.cloudflare.steamstatic.com/steam/apps/400/capsule_sm_120.jpg",
            "$9.99",
        ),
        (
            "Portal 2",
            "https://cdn.cloudflare.steamstatic.com/steam/apps/620/capsule_sm_120.jpg",
            "$1.99",
        ),
    ]:
        assert f">{title}</h2>" in html
        assert f'src="{thumbnail}"' in html
        assert price in html


@pytest.mark.parametrize(("failure", "expected_message"), FAILURES.values(), ids=FAILURES.keys())
def test_cheapshark_failure_shows_its_own_plain_language_message(
    logged_in_client, fake_http, failure, expected_message
):
    fake_http.get(CHEAPSHARK_GAMES_URL, **failure)
    # An uncaught exception becomes a 500 response (an error page) instead of failing the test.
    logged_in_client.raise_request_exception = False

    response = logged_in_client.get(reverse("games:browse"), {"q": "portal"})

    assert response.status_code == 200
    html = unescape(response.content.decode())
    assert 'role="alert"' in html
    assert expected_message in html
    assert "Your saved games are unaffected." in html
    assert 'data-testid="result-card"' not in html


def test_search_with_no_results_suggests_checking_the_spelling(logged_in_client, fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=[])

    response = logged_in_client.get(reverse("games:browse"), {"q": "portl 3"})

    html = unescape(response.content.decode())
    assert "No games found for “portl 3”." in html
    assert "Check the spelling or try a shorter title." in html
    assert 'role="alert"' not in html


def test_search_box_keeps_the_query(logged_in_client, fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))

    response = logged_in_client.get(reverse("games:browse"), {"q": "  portal  "})

    assert 'name="q"' in response.content.decode()
    assert 'value="portal"' in response.content.decode()
    assert fake_http.calls[0].request.params["title"] == "portal"


@pytest.mark.parametrize("query", [None, "", "   "])
def test_blank_search_does_not_call_cheapshark(logged_in_client, fake_http, query):
    params = {} if query is None else {"q": query}

    response = logged_in_client.get(reverse("games:browse"), params)

    assert response.status_code == 200
    assert len(fake_http.calls) == 0
    assert "Search about 30 stores for a PC game." in response.content.decode()


def test_failed_search_points_to_my_games(logged_in_client, fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, status=503)

    html = logged_in_client.get(reverse("games:browse"), {"q": "portal"}).content.decode()

    assert "Search is unavailable right now." in html
    assert f'href="{reverse("games:my_games")}"' in html
    assert "No games found" not in html


def test_search_results_escape_provider_text(logged_in_client, fake_http):
    payload = load_fixture("cheapshark_search_portal.json")[:1]
    payload[0]["external"] = "<script>alert(1)</script>"
    fake_http.get(CHEAPSHARK_GAMES_URL, json=payload)

    html = logged_in_client.get(reverse("games:browse"), {"q": "portal"}).content.decode()

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_long_query_is_cut_to_100_characters_without_trailing_space(logged_in_client, fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=[])

    logged_in_client.get(reverse("games:browse"), {"q": "a" * 99 + " b"})

    assert fake_http.calls[0].request.params["title"] == "a" * 99


@pytest.mark.parametrize(
    ("state", "label"),
    [
        (SavedGame.State.WISHLIST, "On wishlist · View"),
        (SavedGame.State.OBTAINED, "Obtained · View"),
    ],
)
def test_results_already_saved_link_to_the_saved_game_instead_of_save(
    logged_in_client, fake_http, state, label
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))
    user = get_user_model().objects.get(username="player")
    portal = Game.objects.create(
        cheapshark_id="82",
        title="Portal",
        current_price="9.99",
        retail_price="9.99",
        current_store_id="1",
        current_deal_id="deal",
        price_updated_at=timezone.now(),
    )
    priority = SavedGame.Priority.MEDIUM if state == SavedGame.State.WISHLIST else None
    saved = SavedGame.objects.create(user=user, game=portal, state=state, priority=priority)

    html = logged_in_client.get(reverse("games:browse"), {"q": "portal"}).content.decode()

    detail_url = reverse("games:saved_game_detail", args=[saved.pk])
    assert f'href="{detail_url}"' in html
    assert label in html
    # Only Portal 2 (not saved) still offers Save, posting its ID and the current query.
    assert html.count("Save to wishlist") == 1
    assert 'name="game_id" value="36"' in html
    assert 'name="game_id" value="82"' not in html
    assert 'name="q" value="portal"' in html


def test_one_unusable_result_is_skipped_and_the_rest_are_shown(logged_in_client, fake_http):
    payload = load_fixture("cheapshark_search_portal.json")
    payload[0]["cheapest"] = None
    fake_http.get(CHEAPSHARK_GAMES_URL, json=payload)

    html = logged_in_client.get(reverse("games:browse"), {"q": "portal"}).content.decode()

    assert html.count('data-testid="result-card"') == 1
    assert ">Portal 2</h2>" in html
    assert 'role="alert"' not in html
