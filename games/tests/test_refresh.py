import copy
import json
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from conftest import load_fixture
from games import services, wishlist
from games.models import Game, PriceSnapshot, SavedGame
from games.tests.test_browse import FAILURES

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"


def lookup_entry(price, retail="9.99", store_id="7", deal_id="deal-7", title="Portal"):
    """One game as CheapShark's multi-game lookup returns it, with a single cheapest deal."""
    entry = copy.deepcopy(load_fixture("cheapshark_lookup_portal.json"))
    entry["info"]["title"] = title
    entry["deals"] = [
        {"storeID": store_id, "dealID": deal_id, "price": price, "retailPrice": retail}
    ]
    return entry


def make_saved_game(user, cheapshark_id="82", title="Portal", price="1.99", age=timedelta(hours=1)):
    """A wishlist game whose price was last fetched `age` ago, with its first snapshot."""
    fetched_at = timezone.now() - age
    game = Game.objects.create(
        cheapshark_id=cheapshark_id,
        title=title,
        current_price=Decimal(price),
        retail_price=Decimal("9.99"),
        current_store_id="7",
        current_deal_id="deal-7",
        price_updated_at=fetched_at,
    )
    PriceSnapshot.objects.create(
        game=game,
        price=Decimal(price),
        retail_price=Decimal("9.99"),
        store_id="7",
        deal_id="deal-7",
        fetched_at=fetched_at,
    )
    return SavedGame.objects.create(user=user, game=game)


@pytest.fixture
def user(logged_in_client):
    return get_user_model().objects.get(username="player")


def messages_of(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_snapshot_is_added_only_when_the_cheapest_price_changes(logged_in_client, user, fake_http):
    saved = make_saved_game(user, price="1.99")
    refresh_url = reverse("games:refresh_saved_game", args=[saved.pk])

    # Same price, now cheapest at a different store: no new snapshot, but the latest-price
    # fields on the Game are still updated.
    same_price = lookup_entry("1.99", store_id="1", deal_id="d1")
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"82": same_price})
    before = timezone.now()
    response = logged_in_client.post(refresh_url)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:saved_game_detail", args=[saved.pk])
    game = Game.objects.get()
    assert PriceSnapshot.objects.count() == 1
    assert (game.current_price, game.current_store_id, game.current_deal_id) == (
        Decimal("1.99"),
        "1",
        "d1",
    )
    assert game.price_updated_at >= before
    assert messages_of(response) == [
        "Refreshed the price of Portal. No change since the last refresh."
    ]

    # Fifteen minutes later the price has gone up: exactly one new snapshot records it.
    logged_in_client.cookies.pop("messages", None)  # The first message was never displayed.
    Game.objects.update(price_updated_at=timezone.now() - timedelta(minutes=16))
    fake_http.replace(
        "GET", CHEAPSHARK_GAMES_URL, json={"82": lookup_entry("4.99", store_id="25", deal_id="d25")}
    )
    response = logged_in_client.post(refresh_url)

    game.refresh_from_db()
    assert PriceSnapshot.objects.count() == 2
    latest = PriceSnapshot.objects.first()
    assert (latest.price, latest.store_id, latest.deal_id) == (Decimal("4.99"), "25", "d25")
    assert game.current_price == Decimal("4.99")
    assert messages_of(response) == ["Refreshed the price of Portal. It changed to $4.99."]


def central_clock_time(moment):
    """A time as the user reads it in US Central time, e.g. "3:07 PM"."""
    local = moment.astimezone(ZoneInfo("America/Chicago"))
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def test_refreshing_within_15_minutes_skips_the_game_and_says_when_to_try_again(
    logged_in_client, user, fake_http
):
    saved = make_saved_game(user, price="1.99", age=timedelta(minutes=5))
    last_fetched = saved.game.price_updated_at
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"82": lookup_entry("4.99")})

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    assert response.status_code == 302
    # CheapShark isn't asked, and nothing about the game changes.
    assert len(fake_http.calls) == 0
    game = Game.objects.get()
    assert (game.current_price, game.price_updated_at) == (Decimal("1.99"), last_fetched)
    assert PriceSnapshot.objects.count() == 1
    retry_at = central_clock_time(last_fetched + timedelta(minutes=15))
    assert messages_of(response) == [
        f"Portal's price was refreshed less than 15 minutes ago. Try again after {retry_at}."
    ]


def requested_ids(request):
    return parse_qs(urlparse(request.url).query)["ids"][0].split(",")


def test_wishlist_over_25_games_is_fetched_in_batches_before_anything_is_written(
    logged_in_client, user, fake_http
):
    for number in range(1, 28):
        make_saved_game(user, cheapshark_id=str(number), title=f"Game {number:02}", price="1.99")
    refresh_url = reverse("games:refresh_wishlist")
    batches = []
    cheapshark_down_for_batch = {2}

    def fake_lookup(request):
        batches.append(requested_ids(request))
        if len(batches) in cheapshark_down_for_batch:
            return (503, {}, json.dumps({"error": "down"}))
        body = {
            game_id: lookup_entry("0.99", title=f"Game {int(game_id):02}")
            for game_id in batches[-1]
        }
        return (200, {}, json.dumps(body))

    # CheapShark fails on the second batch: the first batch's prices aren't written either.
    fake_http.add_callback("GET", CHEAPSHARK_GAMES_URL, callback=fake_lookup)
    response = logged_in_client.post(refresh_url)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:my_games") + "?tab=wishlist"
    assert [len(batch) for batch in batches] == [25, 2]
    assert set(Game.objects.values_list("current_price", flat=True)) == {Decimal("1.99")}
    assert PriceSnapshot.objects.count() == 27
    assert messages_of(response) == [
        "CheapShark is having problems on its end (error 503). Try again later."
        " No prices were changed. Your saved games are unaffected."
    ]

    # Once CheapShark is back, both batches go through and every game is refreshed once.
    logged_in_client.cookies.pop("messages", None)
    batches.clear()
    cheapshark_down_for_batch.clear()
    response = logged_in_client.post(refresh_url)

    fetched = [game_id for batch in batches for game_id in batch]
    assert [len(batch) for batch in batches] == [25, 2]
    assert sorted(fetched, key=int) == [str(number) for number in range(1, 28)]
    assert set(Game.objects.values_list("current_price", flat=True)) == {Decimal("0.99")}
    assert PriceSnapshot.objects.count() == 54
    assert messages_of(response) == ["Refreshed prices for 27 games · 27 changed."]


ITAD_LOOKUP_URL = "https://api.isthereanydeal.com/games/lookup/v1"
ITAD_HISTORYLOW_URL = "https://api.isthereanydeal.com/games/historylow/v1"
PORTAL_ITAD_ID = "018d937f-1749-73f8-bf5a-8e0aa3cdd9ff"


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")


# --- The multi-game lookup -------------------------------------------------------------


def test_lookup_games_parses_each_game_and_maps_unlisted_ids_to_none(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_many.json"))

    found = services.lookup_games(["82", "612", "999999"])

    assert requested_ids(fake_http.calls[0].request) == ["82", "612", "999999"]
    assert found["999999"] is None
    assert (found["82"]["title"], found["82"]["steam_app_id"]) == ("Portal", "400")
    # The cheapest of LEGO Batman's deals, and no Steam app ID (CheapShark sends null).
    assert found["612"]["steam_app_id"] == ""
    assert found["612"]["cheapest"] == {
        "price": Decimal("3.00"),
        "retail_price": Decimal("19.99"),
        "store_id": "32",
        "deal_id": "k6PFmCflcgFxzyZJW9Lio7GeIlPlXDEtz4bSFgDTo%2B4%3D",
    }
    assert found["612"]["lowest_ever"]["price"] == Decimal("2.28")


def test_lookup_games_treats_a_404_with_no_games_as_none_listed(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, status=404, json=[])

    assert services.lookup_games(["999998", "999999"]) == {"999998": None, "999999": None}


def test_lookup_games_maps_an_unusable_or_dealless_game_to_none_and_keeps_the_rest(fake_http):
    body = {
        "82": lookup_entry("1.99"),
        "83": {"info": {"title": "No deals"}, "deals": []},
        "84": {"info": {}, "deals": [{"price": "oops"}]},
    }
    fake_http.get(CHEAPSHARK_GAMES_URL, json=body)

    found = services.lookup_games(["82", "83", "84"])

    assert found["82"]["cheapest"]["price"] == Decimal("1.99")
    assert (found["83"], found["84"]) == (None, None)


@pytest.mark.parametrize("payload", [["not", "a", "dict"], "text", 42])
def test_lookup_games_rejects_an_unexpected_response_shape(fake_http, payload):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=payload)

    with pytest.raises(services.ApiError, match="unexpected format"):
        services.lookup_games(["82"])


def test_lookup_games_refuses_more_ids_than_one_request_allows():
    with pytest.raises(ValueError):
        services.lookup_games([str(n) for n in range(26)])


# --- Refresh outcomes and messages ------------------------------------------------------


def test_a_game_cheapshark_no_longer_lists_is_reported_and_left_unchanged(
    logged_in_client, user, fake_http
):
    saved = make_saved_game(user, price="1.99")
    last_fetched = saved.game.price_updated_at
    fake_http.get(CHEAPSHARK_GAMES_URL, status=404, json=[])

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    game = Game.objects.get()
    assert (game.current_price, game.price_updated_at) == (Decimal("1.99"), last_fetched)
    assert messages_of(response) == [
        "CheapShark no longer lists Portal, so its price wasn't updated."
    ]


CHEAPSHARK_FAILURES = {
    name: failure
    for name, failure in FAILURES.items()
    # A dict is a valid multi-game lookup (just with no games listed), unlike a search result.
    if name != "unexpected-shape-not-a-list"
}


@pytest.mark.parametrize(
    ("failure", "expected_message"), CHEAPSHARK_FAILURES.values(), ids=CHEAPSHARK_FAILURES.keys()
)
def test_a_cheapshark_failure_changes_nothing_and_says_why(
    logged_in_client, user, fake_http, failure, expected_message
):
    saved = make_saved_game(user, price="1.99")
    last_fetched = saved.game.price_updated_at
    fake_http.get(CHEAPSHARK_GAMES_URL, **failure)

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    assert response.status_code == 302
    game = Game.objects.get()
    assert (game.current_price, game.price_updated_at) == (Decimal("1.99"), last_fetched)
    assert PriceSnapshot.objects.count() == 1
    assert messages_of(response) == [
        f"{expected_message} No prices were changed. Your saved games are unaffected."
    ]


def test_wishlist_refresh_reports_refreshed_skipped_and_unlisted_games(
    logged_in_client, user, fake_http
):
    make_saved_game(user, "1", "Hades", price="9.99")
    make_saved_game(user, "2", "Celeste", price="4.99")
    fresh = make_saved_game(user, "3", "Spelunky", price="7.99", age=timedelta(minutes=10))
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"1": lookup_entry("7.49", title="Hades")})

    response = logged_in_client.post(reverse("games:refresh_wishlist"))

    # The game fetched 10 minutes ago isn't asked for.
    assert sorted(requested_ids(fake_http.calls[0].request)) == ["1", "2"]
    retry_at = central_clock_time(fresh.game.price_updated_at + timedelta(minutes=15))
    assert messages_of(response) == [
        "Refreshed prices for 1 game · 1 changed.",
        f"1 game skipped: their prices were refreshed less than 15 minutes ago."
        f" Try again after {retry_at}.",
        "CheapShark no longer lists Celeste, so its price wasn't updated.",
    ]


def test_wishlist_refresh_within_15_minutes_of_the_last_one_skips_everything(
    logged_in_client, user, fake_http
):
    make_saved_game(user, "1", "Hades", age=timedelta(minutes=3))
    newest = make_saved_game(user, "2", "Celeste", age=timedelta(minutes=1))

    response = logged_in_client.post(reverse("games:refresh_wishlist"))

    assert len(fake_http.calls) == 0
    retry_at = central_clock_time(newest.game.price_updated_at + timedelta(minutes=15))
    assert messages_of(response) == [
        f"Prices were refreshed less than 15 minutes ago. Try again after {retry_at}."
    ]


def test_wishlist_refresh_asks_only_for_the_users_own_wishlist_games(
    logged_in_client, user, other_user, fake_http
):
    make_saved_game(user, "1", "Hades")
    obtained = make_saved_game(user, "2", "Celeste")
    obtained.mark_obtained()
    make_saved_game(other_user, "3", "Spelunky")
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"1": lookup_entry("1.99", title="Hades")})

    logged_in_client.post(reverse("games:refresh_wishlist"))

    assert [requested_ids(call.request) for call in fake_http.calls] == [["1"]]


def test_refreshing_an_empty_wishlist_calls_no_provider(logged_in_client, fake_http):
    response = logged_in_client.post(reverse("games:refresh_wishlist"))

    assert len(fake_http.calls) == 0
    assert messages_of(response) == ["Your wishlist is empty, so there are no prices to refresh."]


def test_refreshing_another_users_game_is_not_found_and_calls_no_provider(
    logged_in_client, other_user, fake_http
):
    theirs = make_saved_game(other_user)

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[theirs.pk]))

    assert response.status_code == 404
    assert len(fake_http.calls) == 0


@pytest.mark.parametrize("name", ["games:refresh_wishlist", "games:refresh_saved_game"])
def test_refresh_needs_a_post(logged_in_client, user, fake_http, name):
    saved = make_saved_game(user)
    args = [saved.pk] if name == "games:refresh_saved_game" else []

    response = logged_in_client.get(reverse(name, args=args))

    assert response.status_code == 405
    assert len(fake_http.calls) == 0


# --- IsThereAnyDeal during a refresh ----------------------------------------------------


def test_refresh_retries_itad_matching_and_stores_its_low(
    logged_in_client, user, fake_http, settings
):
    settings.ITAD_API_KEY = "test-key"
    saved = make_saved_game(user, price="1.99")
    Game.objects.update(steam_app_id="400")
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"82": lookup_entry("1.99")})
    fake_http.get(ITAD_LOOKUP_URL, json=load_fixture("itad_lookup_portal.json"))
    fake_http.post(ITAD_HISTORYLOW_URL, json=load_fixture("itad_historylow_portal.json"))

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    game = Game.objects.get()
    assert game.itad_id == PORTAL_ITAD_ID
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.99"),
        Game.LowSource.ITAD,
    )
    assert messages_of(response) == [
        "Refreshed the price of Portal. No change since the last refresh."
    ]


def test_a_matched_game_skips_matching_and_lows_come_from_one_itad_request(
    logged_in_client, user, fake_http, settings
):
    settings.ITAD_API_KEY = "test-key"
    make_saved_game(user, "82", "Portal")
    make_saved_game(user, "83", "Portal 2")
    Game.objects.update(itad_id=PORTAL_ITAD_ID)
    body = {"82": lookup_entry("1.99"), "83": lookup_entry("1.99", title="Portal 2")}
    fake_http.get(CHEAPSHARK_GAMES_URL, json=body)
    fake_http.post(ITAD_HISTORYLOW_URL, json=load_fixture("itad_historylow_portal.json"))

    logged_in_client.post(reverse("games:refresh_wishlist"))

    itad_calls = [call for call in fake_http.calls if "isthereanydeal" in call.request.url]
    assert len(itad_calls) == 1
    assert json.loads(itad_calls[0].request.body) == [PORTAL_ITAD_ID, PORTAL_ITAD_ID]


def test_an_itad_failure_still_refreshes_with_a_warning_and_cheapsharks_low(
    logged_in_client, user, fake_http, settings
):
    settings.ITAD_API_KEY = "test-key"
    saved = make_saved_game(user, price="1.99")
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"82": lookup_entry("2.49")})
    fake_http.get(ITAD_LOOKUP_URL, status=503, json={})

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    game = Game.objects.get()
    assert game.current_price == Decimal("2.49")
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.99"),
        Game.LowSource.CHEAPSHARK,
    )
    assert messages_of(response) == [
        "Refreshed the price of Portal. It changed to $2.49.",
        "IsThereAnyDeal is having problems on its end (error 503). Try again later."
        " The lowest-ever price couldn't be updated from IsThereAnyDeal, so CheapShark's is"
        " shown.",
    ]


def test_itad_is_not_called_again_after_it_fails_during_a_wishlist_refresh(
    logged_in_client, user, fake_http, settings
):
    settings.ITAD_API_KEY = "test-key"
    for number in range(1, 4):
        make_saved_game(user, str(number), f"Game {number}")
    body = {str(n): lookup_entry("1.99", title=f"Game {n}") for n in range(1, 4)}
    fake_http.get(CHEAPSHARK_GAMES_URL, json=body)
    fake_http.get(ITAD_LOOKUP_URL, status=503, json={})

    response = logged_in_client.post(reverse("games:refresh_wishlist"))

    itad_calls = [call for call in fake_http.calls if "isthereanydeal" in call.request.url]
    assert len(itad_calls) == 1
    assert messages_of(response)[0] == "Refreshed prices for 3 games · 0 changed."
    assert "Lowest-ever prices couldn't be updated from IsThereAnyDeal" in messages_of(response)[1]


# --- Change badge and price history -----------------------------------------------------


def add_snapshot(game, price, minutes_ago, store_id="1"):
    PriceSnapshot.objects.create(
        game=game,
        price=Decimal(price),
        retail_price=Decimal("9.99"),
        store_id=store_id,
        deal_id="d",
        fetched_at=timezone.now() - timedelta(minutes=minutes_ago),
    )
    Game.objects.filter(pk=game.pk).update(current_price=Decimal(price))


def page_text(response):
    return " ".join(strip_tags(response.content.decode()).split())


def history_rows(response):
    """The price-history table's rows as text, newest first."""
    html = response.content.decode()
    table = html[html.index('data-testid="price-history"') : html.index("</table>")]
    rows = table.split("<tr>")[2:]
    return [" ".join(strip_tags(row).split()) for row in rows]


def test_one_snapshot_shows_no_change_badge_and_a_first_recorded_row(logged_in_client, user):
    saved = make_saved_game(user, price="1.99")

    my_games = logged_in_client.get(reverse("games:my_games"))
    detail = logged_in_client.get(reverse("games:saved_game_detail", args=[saved.pk]))

    assert 'data-testid="change-badge"' not in my_games.content.decode()
    assert 'data-testid="change-badge"' not in detail.content.decode()
    rows = history_rows(detail)
    assert len(rows) == 1
    assert rows[0].endswith("$1.99 GOG $9.99 First recorded")


def test_two_snapshots_show_the_drop_on_the_card_and_in_the_history(logged_in_client, user):
    saved = make_saved_game(user, price="4.99")
    add_snapshot(saved.game, "3.49", minutes_ago=1)

    my_games = page_text(logged_in_client.get(reverse("games:my_games")))
    detail = logged_in_client.get(reverse("games:saved_game_detail", args=[saved.pk]))

    assert "▼ $1.50 lower than the previous price" in my_games
    assert "▼ $1.50 lower than the previous price" in page_text(detail)
    rows = history_rows(detail)
    assert [row[row.index("$") :] for row in rows] == [
        "$3.49 Steam $9.99 ▼ $1.50",
        "$4.99 GOG $9.99 First recorded",
    ]


def test_many_snapshots_compare_only_the_two_newest_and_list_every_change(logged_in_client, user):
    saved = make_saved_game(user, price="9.99", age=timedelta(days=3))
    add_snapshot(saved.game, "4.99", minutes_ago=2 * 24 * 60)
    add_snapshot(saved.game, "2.99", minutes_ago=24 * 60)
    add_snapshot(saved.game, "5.49", minutes_ago=5, store_id="25")

    my_games = page_text(logged_in_client.get(reverse("games:my_games")))
    detail = logged_in_client.get(reverse("games:saved_game_detail", args=[saved.pk]))

    assert "▲ $2.50 higher than the previous price" in my_games
    changes = [row.rsplit("$9.99 ", 1)[-1] for row in history_rows(detail)]
    assert changes == ["▲ $2.50", "▼ $2.00", "▼ $5.00", "First recorded"]
    assert history_rows(detail)[0].endswith("$5.49 Epic Games Store $9.99 ▲ $2.50")


def test_my_games_fetches_snapshots_in_one_query_however_many_games(
    logged_in_client, user, django_assert_max_num_queries
):
    for number in range(1, 6):
        saved = make_saved_game(user, str(number), f"Game {number}")
        add_snapshot(saved.game, "0.99", minutes_ago=1)

    # The first visit saves the list's query to the session; count a repeat visit, which
    # doesn't. 8 queries plus the pagination COUNT, however many games.
    logged_in_client.get(reverse("games:my_games"))
    with django_assert_max_num_queries(9):
        response = logged_in_client.get(reverse("games:my_games"))

    assert page_text(response).count("▼ $1.00") == 5


# --- Review fixes -------------------------------------------------------------------------


def test_refreshing_no_games_does_nothing(fake_http):
    result = wishlist.refresh_prices([])

    assert (result.refreshed, result.skipped, result.retry_at) == ([], [], None)
    assert len(fake_http.calls) == 0


def test_one_unusable_itad_low_in_a_batch_keeps_the_others(fake_http, settings):
    settings.ITAD_API_KEY = "test-key"
    good = load_fixture("itad_historylow_portal.json")[0]
    euro = {"id": "other-id", "low": {"price": {"amount": 1, "currency": "EUR"}}}
    odd_id = {"id": ["not", "a", "string"], "low": None}
    fake_http.post(ITAD_HISTORYLOW_URL, json=[odd_id, euro, good])

    lows = services.itad_history_lows([PORTAL_ITAD_ID, "other-id"])

    assert lows["other-id"] is None
    assert lows[PORTAL_ITAD_ID]["price"] == Decimal("0.99")


def test_itad_matching_stops_once_its_time_budget_is_spent(
    logged_in_client, user, fake_http, settings, monkeypatch
):
    settings.ITAD_API_KEY = "test-key"
    monkeypatch.setattr(wishlist, "ITAD_MATCH_BUDGET_SECONDS", 0)
    for number in range(1, 4):
        make_saved_game(user, str(number), f"Game {number}")
    body = {str(n): lookup_entry("1.99", title=f"Game {n}") for n in range(1, 4)}
    fake_http.get(CHEAPSHARK_GAMES_URL, json=body)

    response = logged_in_client.post(reverse("games:refresh_wishlist"))

    # No game is matched, so ITAD isn't called; prices are still refreshed.
    assert not [call for call in fake_http.calls if "isthereanydeal" in call.request.url]
    assert messages_of(response) == ["Refreshed prices for 3 games · 0 changed."]


def test_a_game_written_by_someone_else_during_the_fetch_is_skipped_not_overwritten(
    logged_in_client, user, fake_http
):
    saved = make_saved_game(user, price="1.99")

    def another_save_lands_meanwhile(request):
        # While this refresh waits on CheapShark, another user's save stores an ITAD low.
        Game.objects.update(
            price_updated_at=timezone.now(),
            historical_low=Decimal("0.79"),
            historical_low_source=Game.LowSource.ITAD,
        )
        return (200, {}, json.dumps({"82": lookup_entry("4.99")}))

    fake_http.add_callback("GET", CHEAPSHARK_GAMES_URL, callback=another_save_lands_meanwhile)

    response = logged_in_client.post(reverse("games:refresh_saved_game", args=[saved.pk]))

    game = Game.objects.get()
    assert game.current_price == Decimal("1.99")
    assert (game.historical_low, game.historical_low_source) == (
        Decimal("0.79"),
        Game.LowSource.ITAD,
    )
    assert PriceSnapshot.objects.count() == 1
    assert "Portal's price was refreshed less than 15 minutes ago" in messages_of(response)[0]
