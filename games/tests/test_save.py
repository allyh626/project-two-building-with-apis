from datetime import timedelta
from decimal import Decimal

import pytest
import responses
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from conftest import load_fixture
from games import services, wishlist
from games.models import Game, PriceSnapshot, SavedGame
from games.tests.test_browse import FAILURES

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"
PORTAL_ID = "82"


def fake_portal_lookup(fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_portal.json"))


def save(client, game_id=PORTAL_ID, query="portal"):
    return client.post(reverse("games:save_game"), {"game_id": game_id, "q": query})


def messages_of(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_saving_creates_one_game_snapshot_and_saved_game_with_defaults(logged_in_client, fake_http):
    fake_portal_lookup(fake_http)

    response = save(logged_in_client)

    # Back on the same results, with a confirmation that links to the saved game.
    assert response.status_code == 302
    assert response["Location"] == reverse("games:browse") + "?q=portal"
    assert (Game.objects.count(), PriceSnapshot.objects.count(), SavedGame.objects.count()) == (
        1,
        1,
        1,
    )
    game = Game.objects.get()
    assert (game.cheapshark_id, game.steam_app_id, game.title) == (PORTAL_ID, "400", "Portal")
    # The cheapest deal across stores is the one recorded.
    assert (game.current_price, game.retail_price, game.current_store_id) == (
        Decimal("1.99"),
        Decimal("9.99"),
        "7",
    )
    snapshot = PriceSnapshot.objects.get()
    assert (snapshot.game, snapshot.price, snapshot.retail_price, snapshot.store_id) == (
        game,
        Decimal("1.99"),
        Decimal("9.99"),
        "7",
    )
    saved = SavedGame.objects.get()
    assert saved.user == response.wsgi_request.user
    assert saved.game == game
    assert saved.state == SavedGame.State.WISHLIST
    assert saved.priority == SavedGame.Priority.MEDIUM
    assert saved.notes == ""
    [message] = messages_of(response)
    assert "Saved Portal to your wishlist." in message
    assert f'href="{reverse("games:saved_game_detail", args=[saved.pk])}"' in message
    # The only provider call was the lookup by ID.
    assert len(fake_http.calls) == 1
    assert fake_http.calls[0].request.params == {"id": PORTAL_ID}


def test_saving_a_game_already_in_your_list_adds_nothing_and_says_so(logged_in_client, fake_http):
    fake_portal_lookup(fake_http)
    save(logged_in_client)
    saved = SavedGame.objects.get()
    logged_in_client.get(reverse("games:my_games"))  # shows (and clears) the first message
    # An uncaught exception becomes a 500 response (an error page) instead of failing the test.
    logged_in_client.raise_request_exception = False

    response = save(logged_in_client)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:browse") + "?q=portal"
    assert (Game.objects.count(), PriceSnapshot.objects.count(), SavedGame.objects.count()) == (
        1,
        1,
        1,
    )
    [message] = messages_of(response)
    assert "Portal is already in your list." in message
    assert f'href="{reverse("games:saved_game_detail", args=[saved.pk])}"' in message
    # Nothing new to save, so CheapShark isn't asked again.
    assert len(fake_http.calls) == 1


LOOKUP_FAILURES = {
    **FAILURES,
    "no-longer-listed": (
        {"status": 404, "json": []},
        "CheapShark no longer lists this game.",
    ),
    "empty-response": (
        {"status": 200, "json": []},
        "CheapShark no longer lists this game.",
    ),
    "no-deals": (
        {"status": 200, "json": {**load_fixture("cheapshark_lookup_portal.json"), "deals": []}},
        "CheapShark no longer lists this game.",
    ),
    "unexpected-shape-deal-without-price": (
        {"status": 200, "json": {**load_fixture("cheapshark_lookup_portal.json"), "deals": [{}]}},
        "CheapShark sent data in an unexpected format. Try again later.",
    ),
}


@pytest.mark.parametrize(
    ("failure", "expected_message"), LOOKUP_FAILURES.values(), ids=LOOKUP_FAILURES.keys()
)
def test_cheapshark_failure_while_saving_saves_nothing_and_shows_an_error(
    logged_in_client, fake_http, failure, expected_message
):
    fake_http.get(CHEAPSHARK_GAMES_URL, **failure)
    # An uncaught exception becomes a 500 response (an error page) instead of failing the test.
    logged_in_client.raise_request_exception = False

    response = save(logged_in_client)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:browse") + "?q=portal"
    assert (Game.objects.count(), PriceSnapshot.objects.count(), SavedGame.objects.count()) == (
        0,
        0,
        0,
    )
    [message] = get_messages(response.wsgi_request)
    assert message.level_tag == "error"
    assert expected_message in str(message)
    assert "Your saved games are unaffected." in str(message)


def make_user(username):
    return get_user_model().objects.create_user(username=username, password="a-Strong-pass-123")


def portal_lookup_with_price(price):
    payload = load_fixture("cheapshark_lookup_portal.json")
    payload["deals"] = [{**payload["deals"][1], "price": price}]
    return payload


def test_two_users_saving_the_same_game_share_one_game_row(client, db, fake_http):
    fake_portal_lookup(fake_http)
    first, second = make_user("first"), make_user("second")

    client.force_login(first)
    save(client)
    client.force_login(second)
    save(client)

    game = Game.objects.get()
    assert {saved.user for saved in SavedGame.objects.filter(game=game)} == {first, second}
    # Same price both times, so history isn't padded with a duplicate snapshot.
    assert PriceSnapshot.objects.count() == 1


def test_saving_a_game_fetched_in_the_last_15_minutes_reuses_it_without_calling_cheapshark(
    client, db, fake_http
):
    fake_portal_lookup(fake_http)
    client.force_login(make_user("first"))
    save(client)
    Game.objects.update(price_updated_at=timezone.now() - timedelta(minutes=14))

    client.force_login(make_user("second"))
    response = save(client)

    assert len(fake_http.calls) == 1
    assert SavedGame.objects.count() == 2
    assert PriceSnapshot.objects.count() == 1
    assert "Saved Portal to your wishlist." in str(list(get_messages(response.wsgi_request))[0])


def test_saving_a_known_game_at_a_new_price_adds_a_snapshot_and_updates_the_game(
    client, db, fake_http
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=portal_lookup_with_price("1.99"))
    client.force_login(make_user("first"))
    save(client)
    Game.objects.update(price_updated_at=timezone.now() - timedelta(minutes=16))
    fake_http.replace(responses.GET, CHEAPSHARK_GAMES_URL, json=portal_lookup_with_price("0.99"))

    client.force_login(make_user("second"))
    save(client)

    game = Game.objects.get()
    assert game.current_price == Decimal("0.99")
    assert [snapshot.price for snapshot in game.snapshots.all()] == [
        Decimal("0.99"),
        Decimal("1.99"),
    ]


@pytest.mark.parametrize("game_id", ["", "abc", "82; DROP TABLE", "1" * 21, "８２"])
def test_an_invalid_game_id_is_rejected_without_calling_cheapshark(
    logged_in_client, fake_http, game_id
):
    response = save(logged_in_client, game_id=game_id)

    assert response["Location"] == reverse("games:browse") + "?q=portal"
    assert len(fake_http.calls) == 0
    assert SavedGame.objects.count() == 0
    [message] = get_messages(response.wsgi_request)
    assert message.level_tag == "error"
    assert "couldn't be saved" in str(message)


def test_save_without_a_query_redirects_to_the_empty_browse_page(logged_in_client, fake_http):
    fake_portal_lookup(fake_http)

    response = save(logged_in_client, query="")

    assert response["Location"] == reverse("games:browse")


def test_saving_only_accepts_post(logged_in_client, fake_http):
    response = logged_in_client.get(reverse("games:save_game"), {"game_id": PORTAL_ID})

    assert response.status_code == 405
    assert len(fake_http.calls) == 0


def test_confirmation_message_escapes_the_provider_title(logged_in_client, fake_http):
    payload = load_fixture("cheapshark_lookup_portal.json")
    payload["info"]["title"] = "<script>alert(1)</script>"
    fake_http.get(CHEAPSHARK_GAMES_URL, json=payload)

    save(logged_in_client)
    html = logged_in_client.get(reverse("games:my_games")).content.decode()

    assert "<script>alert(1)</script>" not in html
    assert "Saved &lt;script&gt;alert(1)&lt;/script&gt; to your wishlist." in html


def test_price_time_is_taken_after_the_cheapshark_lookup(logged_in_client, fake_http, monkeypatch):
    real_lookup = services.lookup_game
    lookup_started = {}

    def slow_lookup(game_id):
        lookup_started["at"] = timezone.now()
        details = real_lookup(game_id)
        lookup_started["finished"] = timezone.now()
        return details

    monkeypatch.setattr(services, "lookup_game", slow_lookup)
    fake_portal_lookup(fake_http)

    save(logged_in_client)

    game = Game.objects.get()
    assert game.price_updated_at >= lookup_started["finished"]
    assert game.snapshots.get().fetched_at == game.price_updated_at


def test_another_user_creating_the_same_game_at_the_same_moment_still_saves(
    logged_in_client, fake_http, monkeypatch
):
    fake_portal_lookup(fake_http)
    real_record_save = wishlist.record_save
    calls = []

    def lose_the_race_once(user, details, fetched_at):
        calls.append(1)
        if len(calls) == 1:
            # The other request created the shared Game first.
            Game.objects.create(
                cheapshark_id=PORTAL_ID,
                title="Portal",
                current_price="9.99",
                retail_price="9.99",
                current_store_id="1",
                current_deal_id="deal",
                price_updated_at=fetched_at,
            )
            raise IntegrityError("UNIQUE constraint failed: games_game.cheapshark_id")
        return real_record_save(user, details, fetched_at)

    monkeypatch.setattr(wishlist, "record_save", lose_the_race_once)

    response = save(logged_in_client)

    assert len(calls) == 2
    assert SavedGame.objects.count() == 1
    assert Game.objects.get().current_price == Decimal("1.99")
    assert "Saved Portal to your wishlist." in messages_of(response)[0]


def test_a_write_conflict_that_keeps_failing_shows_a_message_not_an_error_page(
    logged_in_client, fake_http, monkeypatch
):
    fake_portal_lookup(fake_http)

    def always_conflict(user, details, fetched_at):
        raise IntegrityError("simulated")

    monkeypatch.setattr(wishlist, "record_save", always_conflict)
    logged_in_client.raise_request_exception = False

    response = save(logged_in_client)

    assert response.status_code == 302
    assert SavedGame.objects.count() == 0
    [message] = get_messages(response.wsgi_request)
    assert message.level_tag == "error"
    assert "couldn't be saved just now" in str(message)
