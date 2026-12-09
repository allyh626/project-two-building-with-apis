from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from conftest import load_fixture
from games import wishlist
from games.models import Collection, Game, PriceSnapshot, SavedGame
from games.serializers import SavedGameSerializer, StateChanged
from games.tests.test_browse import FAILURES

CHEAPSHARK_GAMES_URL = "https://www.cheapshark.com/api/1.0/games"
ITAD_LOOKUP_URL = "https://api.isthereanydeal.com/games/lookup/v1"
SAVED_GAMES_URL = "/api/saved-games/"


def make_saved_game(user, cheapshark_id="82", title="Portal", obtained=False):
    game = Game.objects.create(
        cheapshark_id=cheapshark_id,
        title=title,
        current_price=Decimal("1.99"),
        retail_price=Decimal("9.99"),
        current_store_id="7",
        current_deal_id="deal-7",
        price_updated_at=timezone.now(),
    )
    saved = SavedGame.objects.create(user=user, game=game)
    if obtained:
        saved.mark_obtained()
    return saved


@pytest.fixture
def user(logged_in_client):
    return get_user_model().objects.get(username="player")


def test_creating_from_a_cheapshark_id_fills_in_details_from_the_server(
    logged_in_client, fake_http
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_portal.json"))

    # Only the ID is used: a title or price sent by the client is ignored.
    response = logged_in_client.post(
        SAVED_GAMES_URL,
        {"cheapshark_id": "82", "title": "Free Money", "current_price": "0.01"},
        content_type="application/json",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["game"]["title"] == "Portal"
    assert body["game"]["current_price"] == "1.99"
    assert body["game"]["retail_price"] == "9.99"
    assert body["state"] == "wishlist"
    assert body["priority"] == SavedGame.Priority.MEDIUM
    assert body["notes"] == ""
    assert body["collections"] == []
    saved = SavedGame.objects.get()
    assert body["id"] == saved.pk
    assert saved.user == response.wsgi_request.user
    assert Game.objects.get().current_price == Decimal("1.99")
    assert PriceSnapshot.objects.count() == 1
    assert response["Location"].endswith(reverse("api:saved-game-detail", args=[saved.pk]))

    # Saving it again is a validation error on the ID, and adds nothing.
    again = logged_in_client.post(
        SAVED_GAMES_URL, {"cheapshark_id": "82"}, content_type="application/json"
    )

    assert again.status_code == 400
    assert again.json() == {"cheapshark_id": ["Portal is already in your list."]}
    assert SavedGame.objects.count() == 1


@pytest.mark.parametrize(
    ("obtained", "change", "field"),
    [
        (False, {"rating": "4.0"}, "rating"),
        (False, {"completion_status": "completed"}, "completion_status"),
        (False, {"priority": None}, "priority"),
        (True, {"priority": 3}, "priority"),
        (True, {"completion_status": ""}, "completion_status"),
        (True, {"rating": "3.3"}, "rating"),
        (True, {"rating": "0"}, "rating"),
        (True, {"rating": "5.5"}, "rating"),
    ],
)
def test_an_update_that_breaks_the_state_or_rating_rules_is_a_400_naming_the_field(
    logged_in_client, user, obtained, change, field
):
    saved = make_saved_game(user, obtained=obtained)
    before = SavedGame.objects.filter(pk=saved.pk).values().get()
    # A rule that slips past validation would reach the database: check what the client gets.
    logged_in_client.raise_request_exception = False

    response = logged_in_client.patch(
        f"{SAVED_GAMES_URL}{saved.pk}/",
        {**change, "notes": "changed"},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert list(response.json()) == [field]
    assert SavedGame.objects.filter(pk=saved.pk).values().get() == before


def test_an_update_that_follows_the_rules_is_saved(logged_in_client, user):
    saved = make_saved_game(user, obtained=True)

    response = logged_in_client.patch(
        f"{SAVED_GAMES_URL}{saved.pk}/",
        {"rating": "3.5", "completion_status": "completed", "notes": "Great ending."},
        content_type="application/json",
    )

    assert response.status_code == 200
    assert (response.json()["rating"], response.json()["completion_status"]) == ("3.5", "completed")
    saved.refresh_from_db()
    assert (saved.rating, saved.completion_status, saved.notes) == (
        Decimal("3.5"),
        "completed",
        "Great ending.",
    )


@pytest.mark.parametrize("name", FAILURES.keys())
def test_a_cheapshark_failure_is_a_503_with_a_readable_detail_and_changes_nothing(
    logged_in_client, user, fake_http, name
):
    failure, expected_message = FAILURES[name]
    saved = make_saved_game(user, cheapshark_id="1", title="Hades")
    Game.objects.filter(pk=saved.game.pk).update(
        price_updated_at=timezone.now() - timedelta(hours=1)
    )
    before = Game.objects.filter(pk=saved.game.pk).values().get()
    fake_http.get(CHEAPSHARK_GAMES_URL, **failure)
    # An uncaught exception would be a 500 error page: check what the client actually gets.
    logged_in_client.raise_request_exception = False

    responses = [
        logged_in_client.post(
            SAVED_GAMES_URL, {"cheapshark_id": "82"}, content_type="application/json"
        )
    ]
    # For a multi-game lookup a JSON object is a valid answer (one listing no games), so that
    # shape is only a failure when creating.
    if name != "unexpected-shape-not-a-list":
        responses.append(logged_in_client.post(f"{SAVED_GAMES_URL}{saved.pk}/refresh-price/"))

    for response in responses:
        assert response.status_code == 503
        assert response.json() == {"detail": expected_message}
    assert SavedGame.objects.count() == 1
    assert Game.objects.filter(pk=saved.game.pk).values().get() == before
    assert PriceSnapshot.objects.count() == 0


def test_an_itad_only_failure_still_creates_the_saved_game_with_a_warning(
    logged_in_client, fake_http, settings
):
    settings.ITAD_API_KEY = "test-key"
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_lookup_portal.json"))
    fake_http.get(ITAD_LOOKUP_URL, status=503, json={"error": "down"})

    response = logged_in_client.post(
        SAVED_GAMES_URL, {"cheapshark_id": "82"}, content_type="application/json"
    )

    assert response.status_code == 201
    body = response.json()
    assert body["game"]["title"] == "Portal"
    # CheapShark's lowest-ever price is the fallback.
    assert (body["game"]["historical_low"], body["game"]["historical_low_source"]) == (
        "0.99",
        "cheapshark",
    )
    assert body.get("warning") == (
        "IsThereAnyDeal is having problems on its end (error 503). Try again later."
        " The lowest-ever price couldn't be updated from IsThereAnyDeal, so CheapShark's is shown."
    )
    assert SavedGame.objects.count() == 1


# --- Access -------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/saved-games/"),
        ("post", "/api/saved-games/"),
        ("get", "/api/saved-games/1/"),
        ("patch", "/api/saved-games/1/"),
        ("delete", "/api/saved-games/1/"),
        ("post", "/api/saved-games/1/obtain/"),
        ("post", "/api/saved-games/1/unobtain/"),
        ("post", "/api/saved-games/1/refresh-price/"),
        ("get", "/api/saved-games/1/price-history/"),
        ("get", "/api/collections/"),
        ("post", "/api/collections/"),
        ("get", "/api/collections/1/"),
        ("get", "/api/search/?q=portal"),
    ],
)
def test_anonymous_api_requests_are_refused_without_calling_a_provider(
    client, fake_http, method, path
):
    response = getattr(client, method)(path, {}, content_type="application/json")

    assert response.status_code == 403
    assert "detail" in response.json()
    assert len(fake_http.calls) == 0


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")


@pytest.mark.parametrize(
    ("method", "suffix"),
    [
        ("get", ""),
        ("patch", ""),
        ("delete", ""),
        ("post", "obtain/"),
        ("post", "unobtain/"),
        ("post", "refresh-price/"),
        ("get", "price-history/"),
    ],
)
def test_another_users_saved_game_is_not_found(
    logged_in_client, other_user, fake_http, method, suffix
):
    theirs = make_saved_game(other_user)
    Game.objects.update(price_updated_at=timezone.now() - timedelta(hours=1))

    response = getattr(logged_in_client, method)(
        f"{SAVED_GAMES_URL}{theirs.pk}/{suffix}",
        {"notes": "mine now"},
        content_type="application/json",
    )

    assert response.status_code == 404
    assert SavedGame.objects.filter(pk=theirs.pk, notes="").exists()
    assert len(fake_http.calls) == 0


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_another_users_collection_is_not_found(logged_in_client, other_user, method):
    theirs = Collection.objects.create(user=other_user, name="Co-op")

    response = getattr(logged_in_client, method)(
        f"/api/collections/{theirs.pk}/", {"name": "Mine"}, content_type="application/json"
    )

    assert response.status_code == 404
    assert Collection.objects.filter(pk=theirs.pk, name="Co-op").exists()


def test_a_saved_game_can_only_join_the_users_own_collections(logged_in_client, user, other_user):
    saved = make_saved_game(user)
    mine = Collection.objects.create(user=user, name="Co-op")
    theirs = Collection.objects.create(user=other_user, name="Theirs")
    url = f"{SAVED_GAMES_URL}{saved.pk}/"

    refused = logged_in_client.patch(
        url, {"collections": [mine.pk, theirs.pk]}, content_type="application/json"
    )
    accepted = logged_in_client.patch(
        url, {"collections": [mine.pk]}, content_type="application/json"
    )

    assert refused.status_code == 400
    assert list(refused.json()) == ["collections"]
    assert accepted.status_code == 200
    assert accepted.json()["collections"] == [mine.pk]
    assert list(saved.collections.all()) == [mine]


# --- Creating -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "fake"),
    [
        ({}, None),
        ({"cheapshark_id": "abc"}, None),
        ({"cheapshark_id": "999999"}, {"status": 404, "json": []}),
        ({"cheapshark_id": "999999"}, {"status": 200, "json": []}),
    ],
    ids=["missing", "not-an-id", "not-listed-404", "not-listed-empty"],
)
def test_creating_with_a_bad_or_unlisted_id_is_a_400_naming_the_id(
    logged_in_client, fake_http, payload, fake
):
    if fake:
        fake_http.get(CHEAPSHARK_GAMES_URL, **fake)

    response = logged_in_client.post(SAVED_GAMES_URL, payload, content_type="application/json")

    assert response.status_code == 400
    assert list(response.json()) == ["cheapshark_id"]
    assert SavedGame.objects.count() == 0
    if fake:
        assert response.json()["cheapshark_id"] == ["CheapShark no longer lists this game."]


def test_deleting_a_saved_game_keeps_the_game_and_its_history(logged_in_client, user):
    saved = make_saved_game(user)
    PriceSnapshot.objects.create(
        game=saved.game,
        price=Decimal("1.99"),
        retail_price=Decimal("9.99"),
        store_id="7",
        deal_id="deal-7",
        fetched_at=timezone.now(),
    )

    response = logged_in_client.delete(f"{SAVED_GAMES_URL}{saved.pk}/")

    assert response.status_code == 204
    assert SavedGame.objects.count() == 0
    assert (Game.objects.count(), PriceSnapshot.objects.count()) == (1, 1)


# --- State changes ------------------------------------------------------------------------


def test_obtain_and_unobtain_follow_the_page_rules_and_keep_notes_and_collections(
    logged_in_client, user
):
    saved = make_saved_game(user)
    saved.notes = "Wait for $1."
    saved.save()
    collection = Collection.objects.create(user=user, name="Puzzle")
    collection.saved_games.add(saved)
    url = f"{SAVED_GAMES_URL}{saved.pk}/"

    obtained = logged_in_client.post(f"{url}obtain/")
    again = logged_in_client.post(f"{url}obtain/")

    assert obtained.status_code == 200
    body = obtained.json()
    assert (body["state"], body["priority"], body["rating"], body["completion_status"]) == (
        "obtained",
        None,
        None,
        "not_started",
    )
    assert body["date_obtained"] is not None
    assert (body["notes"], body["collections"]) == ("Wait for $1.", [collection.pk])
    assert again.status_code == 409
    assert again.json() == {"detail": "Portal is already obtained."}

    logged_in_client.patch(url, {"rating": "4.5"}, content_type="application/json")
    back = logged_in_client.post(f"{url}unobtain/")
    back_again = logged_in_client.post(f"{url}unobtain/")

    assert back.status_code == 200
    body = back.json()
    assert (body["state"], body["priority"], body["rating"], body["completion_status"]) == (
        "wishlist",
        SavedGame.Priority.MEDIUM,
        None,
        "",
    )
    assert body["date_obtained"] is None
    assert (body["notes"], body["collections"]) == ("Wait for $1.", [collection.pk])
    assert back_again.status_code == 409


def test_state_and_dates_cannot_be_changed_by_an_update(logged_in_client, user):
    saved = make_saved_game(user)

    response = logged_in_client.patch(
        f"{SAVED_GAMES_URL}{saved.pk}/",
        {"state": "obtained", "date_obtained": "2026-01-01T00:00:00Z", "priority": 3},
        content_type="application/json",
    )

    assert response.status_code == 200
    saved.refresh_from_db()
    assert (saved.state, saved.date_obtained, saved.priority) == ("wishlist", None, 3)


# --- Refreshing and history ---------------------------------------------------------------


def test_refresh_price_records_a_change_then_respects_the_15_minute_limit(
    logged_in_client, user, fake_http
):
    saved = make_saved_game(user, cheapshark_id="82")
    Game.objects.update(price_updated_at=timezone.now() - timedelta(hours=1))
    lookup = load_fixture("cheapshark_lookup_portal.json")
    fake_http.get(CHEAPSHARK_GAMES_URL, json={"82": {**lookup, "deals": [lookup["deals"][0]]}})
    url = f"{SAVED_GAMES_URL}{saved.pk}/refresh-price/"
    new_price = lookup["deals"][0]["price"]

    first = logged_in_client.post(url)
    second = logged_in_client.post(url)

    assert first.status_code == 200
    assert first.json()["changed"] is True
    assert first.json()["warnings"] == []
    assert Decimal(first.json()["game"]["current_price"]) == Decimal(new_price)
    assert PriceSnapshot.objects.count() == 1
    assert second.status_code == 429
    assert "refreshed less than 15 minutes ago. Try again after" in second.json()["detail"]
    assert 800 < int(second["Retry-After"]) <= 900
    assert len(fake_http.calls) == 1


def test_refresh_price_warns_when_cheapshark_no_longer_lists_the_game(
    logged_in_client, user, fake_http
):
    saved = make_saved_game(user, cheapshark_id="82")
    Game.objects.update(price_updated_at=timezone.now() - timedelta(hours=1))
    fake_http.get(CHEAPSHARK_GAMES_URL, status=404, json=[])

    response = logged_in_client.post(f"{SAVED_GAMES_URL}{saved.pk}/refresh-price/")

    assert response.status_code == 200
    assert response.json()["changed"] is False
    assert response.json()["warnings"] == [
        "CheapShark no longer lists Portal, so its price wasn't updated."
    ]


def test_price_history_is_newest_first_and_paginated(logged_in_client, user):
    saved = make_saved_game(user)
    now = timezone.now()
    for days, price in [(3, "9.99"), (2, "4.99"), (1, "1.99")]:
        PriceSnapshot.objects.create(
            game=saved.game,
            price=Decimal(price),
            retail_price=Decimal("9.99"),
            store_id="1",
            deal_id="deal",
            fetched_at=now - timedelta(days=days),
        )

    response = logged_in_client.get(f"{SAVED_GAMES_URL}{saved.pk}/price-history/")

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 3
    assert [row["price"] for row in body["results"]] == ["1.99", "4.99", "9.99"]
    assert body["results"][0]["store_name"] == "Steam"


# --- Listing ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"page": "2"},
        {"q": "game 1"},
        {"priority": "3", "sort": "title"},
        {"on_sale": "1", "sort": "price"},
        {"tab": "obtained"},
        {"tab": "obtained", "sort": "title", "page": "2"},
        {"sort": "not-a-sort", "priority": "9"},
        {"page": "abc"},
        {"page": "99"},
        {"tab": "obtained", "page": "0"},
    ],
)
def test_list_filters_sorting_and_pages_match_my_games(logged_in_client, user, params):
    for number in range(1, 26):
        saved = make_saved_game(user, cheapshark_id=str(number), title=f"Game {number}")
        Game.objects.filter(pk=saved.game.pk).update(
            current_price=Decimal(number % 7 + 1), retail_price=Decimal("5")
        )
        if number % 3 == 0:
            saved.priority = SavedGame.Priority.HIGH
            saved.save()
        if number > 13:
            saved.mark_obtained()

    page = logged_in_client.get(reverse("games:my_games"), params).context["page"]
    response = logged_in_client.get(SAVED_GAMES_URL, params)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == page.paginator.count
    assert [game["id"] for game in body["results"]] == [saved.pk for saved in page]
    assert len(body["results"]) <= 10


# --- Collections --------------------------------------------------------------------------


def test_collections_can_be_created_renamed_and_deleted_leaving_games_saved(
    logged_in_client, user, other_user
):
    saved = make_saved_game(user)
    Collection.objects.create(user=other_user, name="Co-op")  # another user's name is free

    created = logged_in_client.post(
        "/api/collections/", {"name": "Co-op"}, content_type="application/json"
    )
    duplicate = logged_in_client.post(
        "/api/collections/", {"name": "CO-OP"}, content_type="application/json"
    )
    collection = Collection.objects.get(user=user)
    collection.saved_games.add(saved)
    renamed = logged_in_client.patch(
        f"/api/collections/{collection.pk}/",
        {"name": "Couch co-op"},
        content_type="application/json",
    )
    listed = logged_in_client.get("/api/collections/")
    deleted = logged_in_client.delete(f"/api/collections/{collection.pk}/")

    assert created.status_code == 201
    assert created.json() == {"id": collection.pk, "name": "Co-op", "saved_games": []}
    assert duplicate.status_code == 400
    assert duplicate.json() == {"name": ["You already have a collection with that name."]}
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Couch co-op"
    assert listed.json()["results"] == [
        {"id": collection.pk, "name": "Couch co-op", "saved_games": [saved.pk]}
    ]
    assert deleted.status_code == 204
    assert not Collection.objects.filter(user=user).exists()
    assert SavedGame.objects.filter(pk=saved.pk).exists()


# --- Search -------------------------------------------------------------------------------


def test_search_returns_results_marked_with_the_users_saved_games(
    logged_in_client, user, fake_http
):
    fake_http.get(CHEAPSHARK_GAMES_URL, json=load_fixture("cheapshark_search_portal.json"))
    results = load_fixture("cheapshark_search_portal.json")
    saved = make_saved_game(user, cheapshark_id=results[0]["gameID"], title=results[0]["external"])

    response = logged_in_client.get("/api/search/", {"q": "portal"})

    assert response.status_code == 200
    body = response.json()["results"]
    assert [result["id"] for result in body] == [result["gameID"] for result in results]
    assert body[0]["saved_game"] == {"id": saved.pk, "state": "wishlist"}
    assert body[1]["saved_game"] is None
    assert body[0]["cheapest"] == results[0]["cheapest"]
    assert body[0]["buy_url"].startswith("https://www.cheapshark.com/redirect?dealID=")
    assert fake_http.calls[0].request.params["title"] == "portal"


def test_search_without_a_title_is_a_400_naming_q(logged_in_client, fake_http):
    response = logged_in_client.get("/api/search/", {"q": "   "})

    assert response.status_code == 400
    assert list(response.json()) == ["q"]
    assert len(fake_http.calls) == 0


def test_search_outage_is_a_503(logged_in_client, fake_http):
    fake_http.get(CHEAPSHARK_GAMES_URL, status=502)

    response = logged_in_client.get("/api/search/", {"q": "portal"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "CheapShark is having problems on its end (error 502). Try again later."
    }


def test_a_refresh_skipped_after_the_provider_calls_still_answers_429_with_its_warnings(
    logged_in_client, user, monkeypatch
):
    # Another refresh wrote the game while this one called the providers, and ITAD failed.
    saved = make_saved_game(user)
    skipped = wishlist.RefreshResult(
        skipped=[saved.game],
        retry_at=timezone.now() + timedelta(minutes=15),
        warning="IsThereAnyDeal is down.",
    )
    monkeypatch.setattr(wishlist, "refresh_prices", lambda games: skipped)

    response = logged_in_client.post(f"{SAVED_GAMES_URL}{saved.pk}/refresh-price/")

    assert response.status_code == 429
    assert response.json()["detail"].startswith("Portal's price was refreshed less than 15 minutes")
    assert response.json()["warnings"] == ["IsThereAnyDeal is down."]


def test_an_update_from_a_stale_copy_never_undoes_a_state_change(rf, user):
    stale = make_saved_game(user)
    SavedGame.objects.get(pk=stale.pk).mark_obtained()  # another request obtains it meanwhile
    request = rf.patch("/")
    request.user = user

    serializer = SavedGameSerializer(
        stale, data={"notes": "edited"}, partial=True, context={"request": request}
    )
    assert serializer.is_valid(), serializer.errors
    serializer.save()

    current = SavedGame.objects.get(pk=stale.pk)
    assert (current.state, current.priority, current.notes) == ("obtained", None, "edited")
    assert current.date_obtained is not None


def test_a_state_change_never_undoes_a_notes_edit(user):
    stale = make_saved_game(user)
    SavedGame.objects.filter(pk=stale.pk).update(notes="edited meanwhile")

    stale.mark_obtained()

    assert SavedGame.objects.get(pk=stale.pk).notes == "edited meanwhile"


def test_an_update_the_state_change_made_invalid_is_a_409(rf, user):
    stale = make_saved_game(user)
    SavedGame.objects.get(pk=stale.pk).mark_obtained()
    request = rf.patch("/")
    request.user = user

    serializer = SavedGameSerializer(
        stale, data={"priority": 3}, partial=True, context={"request": request}
    )
    assert serializer.is_valid(), serializer.errors

    with pytest.raises(StateChanged):
        serializer.save()

    assert SavedGame.objects.get(pk=stale.pk).priority is None
