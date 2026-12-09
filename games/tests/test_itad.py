import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from conftest import load_fixture
from games import services
from games.models import Game, SavedGame

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"

ITAD_LOOKUP_URL = "https://api.isthereanydeal.com/games/lookup/v1"
ITAD_SEARCH_URL = "https://api.isthereanydeal.com/games/search/v1"
ITAD_HISTORYLOW_URL = "https://api.isthereanydeal.com/games/historylow/v1"
PORTAL_ITAD_ID = "018d937f-1749-73f8-bf5a-8e0aa3cdd9ff"


@pytest.fixture(autouse=True)
def itad_key(settings):
    settings.ITAD_API_KEY = "test-key"


@pytest.mark.parametrize(
    ("steam_app_id", "lookup", "title", "search", "expected"),
    [
        # The Steam app ID match wins: no title search is made.
        ("400", "itad_lookup_portal.json", "Portal", None, PORTAL_ITAD_ID),
        # No app ID match, so the exact title (any case) is the fallback, not the first result.
        ("400", "itad_lookup_not_found.json", "pORTAL", "itad_search_portal.json", PORTAL_ITAD_ID),
        # No Steam app ID at all: straight to the title search.
        ("", None, "Portal", "itad_search_portal.json", PORTAL_ITAD_ID),
        # A fuzzy title ("Portal 2", "Portal Knights" for "Portal: Prelude") is rejected.
        ("", None, "Portal: Prelude", "itad_search_portal.json", None),
    ],
    ids=["app-id-wins", "exact-title-fallback", "no-app-id", "fuzzy-title-rejected"],
)
def test_itad_matching_prefers_app_id_then_exact_title(
    fake_http, steam_app_id, lookup, title, search, expected
):
    if lookup:
        fake_http.get(ITAD_LOOKUP_URL, json=load_fixture(lookup))
    if search:
        fake_http.get(ITAD_SEARCH_URL, json=load_fixture(search))

    assert services.find_itad_id(steam_app_id, title) == expected

    called = [call.request.url.split("?")[0] for call in fake_http.calls]
    expected_calls = ([ITAD_LOOKUP_URL] if lookup else []) + ([ITAD_SEARCH_URL] if search else [])
    assert called == expected_calls


def test_itad_failure_while_saving_still_saves_with_cheapshark_low_and_warns(
    logged_in_client, fake_http
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_portal.json"))
    fake_http.get(ITAD_LOOKUP_URL, status=503, json={"error": "down"})

    response = logged_in_client.post(reverse("games:save_game"), {"game_id": "82", "q": "portal"})

    assert response.status_code == 302
    saved = SavedGame.objects.select_related("game").get()
    game = saved.game
    # CheapShark's cheapestPriceEver is the fallback, and its source is recorded.
    assert game.historical_low == Decimal("0.99")
    assert game.historical_low_date == datetime.fromtimestamp(1338922508, tz=UTC)
    assert game.historical_low_source == Game.LowSource.CHEAPSHARK
    assert game.itad_id == ""
    messages = [(m.level_tag, str(m)) for m in get_messages(response.wsgi_request)]
    assert messages[0][0] == "success"
    assert "Saved Portal to your wishlist." in messages[0][1]
    assert messages[1] == (
        "warning",
        "IsThereAnyDeal is having problems on its end (error 503). Try again later."
        " The lowest-ever price couldn't be updated from IsThereAnyDeal, so CheapShark's is shown.",
    )


def save_portal(client):
    return client.post(reverse("games:save_game"), {"game_id": "82", "q": "portal"})


def messages_of(response):
    return [(m.level_tag, str(m)) for m in get_messages(response.wsgi_request)]


def fake_cheapshark_portal(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_portal.json"))


def test_saving_with_itad_stores_its_historical_low(logged_in_client, fake_http):
    fake_cheapshark_portal(fake_http)
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_portal.json"))
    fake_http.post(ITAD_HISTORYLOW_URL, json=load_fixture("itad_historylow_portal.json"))

    response = save_portal(logged_in_client)

    game = Game.objects.get()
    assert game.itad_id == PORTAL_ITAD_ID
    assert game.historical_low == Decimal("0.99")
    assert game.historical_low_date == datetime(2017, 6, 23, 2, 15, 23, tzinfo=UTC)
    assert game.historical_low_source == Game.LowSource.ITAD
    assert [level for level, _ in messages_of(response)] == ["success"]
    history_call = fake_http.calls[-1].request
    assert json.loads(history_call.body) == [PORTAL_ITAD_ID]
    assert history_call.params == {"key": "test-key", "country": "US"}


def test_without_an_itad_match_the_cheapshark_low_is_used_without_a_warning(
    logged_in_client, fake_http
):
    fake_cheapshark_portal(fake_http)
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_not_found.json"))
    fake_http.get(ITAD_SEARCH_URL, json=[])

    response = save_portal(logged_in_client)

    game = Game.objects.get()
    assert (game.itad_id, game.historical_low, game.historical_low_source) == (
        "",
        Decimal("0.99"),
        Game.LowSource.CHEAPSHARK,
    )
    assert [level for level, _ in messages_of(response)] == ["success"]


def test_with_no_itad_key_itad_is_never_called(logged_in_client, fake_http, settings):
    settings.ITAD_API_KEY = ""
    fake_cheapshark_portal(fake_http)

    response = save_portal(logged_in_client)

    assert [call.request.url.split("?")[0] for call in fake_http.calls] == [CHEAPSHARK_GAMES_URL]
    game = Game.objects.get()
    assert game.historical_low_source == Game.LowSource.CHEAPSHARK
    assert [level for level, _ in messages_of(response)] == ["success"]


def test_an_itad_failure_on_the_history_low_keeps_the_match_found(logged_in_client, fake_http):
    fake_cheapshark_portal(fake_http)
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_portal.json"))
    fake_http.post(ITAD_HISTORYLOW_URL, status=429, headers={"Retry-After": "30"})

    response = save_portal(logged_in_client)

    game = Game.objects.get()
    assert game.itad_id == PORTAL_ITAD_ID
    assert game.historical_low_source == Game.LowSource.CHEAPSHARK
    assert messages_of(response)[1] == (
        "warning",
        "IsThereAnyDeal is getting too many requests right now. Try again in 30 seconds."
        " The lowest-ever price couldn't be updated from IsThereAnyDeal, so CheapShark's is shown.",
    )


def make_stale_itad_game():
    """Portal as another user saved it earlier, matched to ITAD, with prices over 15 min old."""
    return Game.objects.create(
        cheapshark_id="82",
        title="Portal",
        current_price="9.99",
        retail_price="9.99",
        current_store_id="1",
        current_deal_id="deal",
        price_updated_at=timezone.now() - timedelta(hours=1),
        itad_id=PORTAL_ITAD_ID,
        historical_low="0.79",
        historical_low_source=Game.LowSource.ITAD,
    )


def test_a_game_already_matched_to_itad_skips_matching(logged_in_client, fake_http):
    make_stale_itad_game()
    fake_cheapshark_portal(fake_http)
    fake_http.post(ITAD_HISTORYLOW_URL, json=load_fixture("itad_historylow_portal.json"))

    save_portal(logged_in_client)

    assert ITAD_LOOKUP_URL not in [call.request.url.split("?")[0] for call in fake_http.calls]
    assert Game.objects.get().historical_low == Decimal("0.99")


def test_an_itad_failure_keeps_an_earlier_itad_low(logged_in_client, fake_http):
    make_stale_itad_game()
    fake_cheapshark_portal(fake_http)
    fake_http.post(ITAD_HISTORYLOW_URL, status=500)

    response = save_portal(logged_in_client)

    game = Game.objects.get()
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.79"),
        Game.LowSource.ITAD,
    )
    assert SavedGame.objects.count() == 1
    assert messages_of(response)[1][1].endswith(
        "couldn't be updated from IsThereAnyDeal, so the last one found there is shown."
    )


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"not": "a list"},
        [{"id": PORTAL_ITAD_ID, "low": {"price": {"amount": 1, "currency": "EUR"}}}],
    ],
    ids=["not-a-list", "not-usd"],
)
def test_an_unexpected_history_low_shape_is_an_itad_failure(fake_http, bad_payload):
    fake_http.post(ITAD_HISTORYLOW_URL, json=bad_payload)

    with pytest.raises(services.ApiError, match="IsThereAnyDeal sent data in an unexpected format"):
        services.itad_history_low(PORTAL_ITAD_ID)


def test_itad_with_no_low_returns_none(fake_http):
    fake_http.post(ITAD_HISTORYLOW_URL, json=[{"id": PORTAL_ITAD_ID, "low": None}])

    assert services.itad_history_low(PORTAL_ITAD_ID) is None


# --- Pages -------------------------------------------------------------------


def saved_portal_for(client, **game_fields):
    user = get_user_model().objects.get(username="player")
    game = Game.objects.create(
        cheapshark_id="82",
        title="Portal",
        current_price="1.99",
        retail_price="9.99",
        current_store_id="7",
        current_deal_id="deal",
        price_updated_at=timezone.now(),
        **game_fields,
    )
    return SavedGame.objects.create(user=user, game=game)


@pytest.mark.parametrize("page", ["my_games", "detail"])
def test_pages_show_the_itad_low_with_a_credit_link_and_badge(logged_in_client, page):
    saved = saved_portal_for(
        logged_in_client,
        historical_low="1.99",
        historical_low_date=datetime(2017, 6, 23, tzinfo=UTC),
        historical_low_source=Game.LowSource.ITAD,
    )
    url = (
        reverse("games:my_games")
        if page == "my_games"
        else reverse("games:saved_game_detail", args=[saved.pk])
    )

    html = logged_in_client.get(url).content.decode()

    assert "$1.99" in html
    assert "🔥 All-time low" in html
    assert 'href="https://isthereanydeal.com/" target="_blank"' in html


def test_pages_show_the_cheapshark_source_and_near_badge(logged_in_client):
    saved = saved_portal_for(
        logged_in_client, historical_low="1.89", historical_low_source=Game.LowSource.CHEAPSHARK
    )

    for url in (reverse("games:my_games"), reverse("games:saved_game_detail", args=[saved.pk])):
        html = logged_in_client.get(url).content.decode()
        assert "Near all-time low" in html
        assert "🔥 All-time low" not in html
        assert "CheapShark" in html.split("<footer")[0]
        assert 'href="https://isthereanydeal.com/" target="_blank"' not in html


def test_pages_say_lowest_ever_unavailable_without_a_low(logged_in_client):
    saved = saved_portal_for(logged_in_client)

    for url in (reverse("games:my_games"), reverse("games:saved_game_detail", args=[saved.pk])):
        html = logged_in_client.get(url).content.decode()
        assert "Lowest ever: unavailable" in html
        # No badge (the Filters dropdown's "Near all-time low" option is not a badge).
        assert "🔥 All-time low" not in html
        assert '<span class="badge badge-accent' not in html


DOOM_GAME = {"id": "doom-game", "title": "DOOM", "type": "game"}
DOOM_DLC = {"id": "doom-dlc", "title": "Doom", "type": "dlc"}
DOOM_OTHER_GAME = {"id": "doom-1993", "title": "Doom", "type": "game"}


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([DOOM_DLC, DOOM_GAME], "doom-game"),  # one game among same-title results: take it
        ([DOOM_GAME, DOOM_OTHER_GAME], None),  # two games share the title: don't guess
        ([DOOM_DLC], None),  # the only exact title is a DLC, not a game
    ],
    ids=["single-game-wins", "ambiguous-rejected", "dlc-only-rejected"],
)
def test_title_matching_accepts_only_a_single_exact_game(fake_http, results, expected):
    fake_http.get(ITAD_SEARCH_URL, json=results)

    assert services.find_itad_id("", "Doom") == expected


def test_itad_requests_use_a_shorter_timeout(fake_http):
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_portal.json"))
    fake_http.post(ITAD_HISTORYLOW_URL, json=load_fixture("itad_historylow_portal.json"))

    services.itad_history_low(services.find_itad_id("400", "Portal"))

    assert [call.request.req_kwargs["timeout"] for call in fake_http.calls] == [5, 5]


@pytest.mark.parametrize(
    "itad_setup",
    ["no-key", "no-low"],
)
def test_an_earlier_itad_low_is_never_replaced_by_cheapsharks(
    logged_in_client, fake_http, settings, itad_setup
):
    make_stale_itad_game()
    fake_cheapshark_portal(fake_http)
    if itad_setup == "no-key":
        settings.ITAD_API_KEY = ""
    else:
        fake_http.post(ITAD_HISTORYLOW_URL, json=[{"id": PORTAL_ITAD_ID, "low": None}])

    response = save_portal(logged_in_client)

    game = Game.objects.get()
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.79"),
        Game.LowSource.ITAD,
    )
    assert [level for level, _ in messages_of(response)] == ["success"]


def test_a_save_with_no_low_from_either_provider_keeps_the_stored_low(logged_in_client, fake_http):
    game = make_stale_itad_game()
    game.historical_low_source = Game.LowSource.CHEAPSHARK
    game.itad_id = ""
    game.save()
    without_low = load_fixture("cheapshark_lookup_portal.json")
    del without_low["cheapestPriceEver"]
    fake_http.get(CHEAPSHARK_GAMES_URL, json=without_low)
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_not_found.json"))
    fake_http.get(ITAD_SEARCH_URL, json=[])

    save_portal(logged_in_client)

    game.refresh_from_db()
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.79"),
        Game.LowSource.CHEAPSHARK,
    )
