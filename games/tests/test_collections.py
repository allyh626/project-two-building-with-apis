import re
from html import unescape

import pytest
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.urls import reverse

from games.forms import CollectionForm
from games.models import Collection, SavedGame
from games.tests.test_my_games import make_game


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="player", password="a-Strong-pass-123")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")


def test_duplicate_collection_name_is_a_form_error_for_the_same_user_only(user, other_user):
    Collection.objects.create(user=user, name="Co-op with friends")

    # The same name, in any case, is rejected for the same user with an error on the name.
    duplicate = CollectionForm(data={"name": "co-op WITH friends"}, user=user)

    assert not duplicate.is_valid()
    assert duplicate.errors["name"] == ["You already have a collection with that name."]

    # Another user can use the name.
    theirs = CollectionForm(data={"name": "Co-op with friends"}, user=other_user)

    assert theirs.is_valid()
    theirs.save()
    assert Collection.objects.filter(name="Co-op with friends").count() == 2


@pytest.mark.parametrize("state", ["wishlist", "obtained"])
def test_detail_form_offers_and_accepts_only_the_users_own_collections(
    client, user, other_user, state
):
    client.force_login(user)
    saved = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    if state == "obtained":
        saved.mark_obtained()
    coop = Collection.objects.create(user=user, name="Co-op with friends")
    cheap = Collection.objects.create(user=user, name="Under $10")
    theirs = Collection.objects.create(user=other_user, name="Their secret list")
    url = reverse("games:saved_game_detail", args=[saved.pk])
    details = (
        {"priority": "2", "notes": ""}
        if state == "wishlist"
        else {"rating": "", "completion_status": "not_started", "notes": ""}
    )

    # The form lists the user's own collections only.
    html = unescape(client.get(url).content.decode())

    assert "Co-op with friends" in html
    assert "Under $10" in html
    assert "Their secret list" not in html
    assert f'name="collections" value="{theirs.pk}"' not in html

    # A hand-made POST naming another user's collection is rejected and links nothing.
    rejected = client.post(url, {**details, "collections": [coop.pk, theirs.pk]})

    assert rejected.status_code == 200
    assert "Select a valid choice." in unescape(rejected.content.decode())
    assert list(saved.collections.all()) == []
    assert list(theirs.saved_games.all()) == []

    # The user's own collections are saved: two, then none.
    saved_two = client.post(url, {**details, "collections": [coop.pk, cheap.pk]})

    assert saved_two.status_code == 302
    assert set(saved.collections.all()) == {coop, cheap}

    client.post(url, details)

    assert list(saved.collections.all()) == []


def test_deleting_a_collection_needs_confirmation_and_keeps_its_games(client, user):
    client.force_login(user)
    hades = SavedGame.objects.create(user=user, game=make_game("1", "Hades"), notes="Co-op?")
    celeste = SavedGame.objects.create(user=user, game=make_game("2", "Celeste"))
    celeste.mark_obtained()
    coop = Collection.objects.create(user=user, name="Co-op with friends")
    favorites = Collection.objects.create(user=user, name="Favorites")
    coop.saved_games.add(hades, celeste)
    favorites.saved_games.add(hades)
    url = reverse("games:collection_delete", args=[coop.pk])

    # Opening the page only asks, and says the games stay saved.
    confirm_page = client.get(url)

    assert confirm_page.status_code == 200
    html = unescape(confirm_page.content.decode())
    assert "Delete the collection Co-op with friends?" in html
    assert "The 2 games in it stay saved" in html
    assert f'<form method="post" action="{url}"' in html
    assert Collection.objects.filter(pk=coop.pk).exists()

    # Confirming deletes the collection and its links only.
    response = client.post(url)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:my_games")
    assert not Collection.objects.filter(pk=coop.pk).exists()
    assert SavedGame.objects.filter(pk__in=[hades.pk, celeste.pk]).count() == 2
    hades.refresh_from_db()
    celeste.refresh_from_db()
    assert hades.notes == "Co-op?"
    assert hades.state == SavedGame.State.WISHLIST
    assert celeste.state == SavedGame.State.OBTAINED
    assert list(hades.collections.all()) == [favorites]
    assert list(celeste.collections.all()) == []


def messages_of(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_creating_a_collection_saves_it_for_the_user_and_returns_to_my_games(client, user):
    client.force_login(user)

    page = client.get(reverse("games:collection_create"))
    response = client.post(reverse("games:collection_create"), {"name": "  Under $10  "})

    assert page.status_code == 200
    assert response.status_code == 302
    assert response["Location"] == reverse("games:my_games")
    collection = Collection.objects.get()
    assert (collection.user, collection.name) == (user, "Under $10")
    assert messages_of(response) == ["Created the collection Under $10."]


def test_creating_a_collection_returns_to_a_safe_next_page_only(client, user):
    client.force_login(user)
    back = reverse("games:my_games") + "?tab=obtained"

    to_my_games = client.post(reverse("games:collection_create"), {"name": "A", "next": back})
    offsite = client.post(
        reverse("games:collection_create"), {"name": "B", "next": "https://evil.example/"}
    )

    assert to_my_games["Location"] == back
    assert offsite["Location"] == reverse("games:my_games")


def test_duplicate_name_on_the_page_shows_a_form_error_and_creates_nothing(client, user):
    client.force_login(user)
    Collection.objects.create(user=user, name="Favorites")

    response = client.post(reverse("games:collection_create"), {"name": "favorites"})

    assert response.status_code == 200
    assert "You already have a collection with that name." in unescape(response.content.decode())
    assert Collection.objects.count() == 1


def test_blank_name_is_rejected(client, user):
    client.force_login(user)

    response = client.post(reverse("games:collection_create"), {"name": "   "})

    assert response.status_code == 200
    assert "This field is required." in response.content.decode()
    assert not Collection.objects.exists()


def test_renaming_keeps_the_games_and_allows_a_change_of_case(client, user):
    client.force_login(user)
    collection = Collection.objects.create(user=user, name="co-op")
    saved = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    collection.saved_games.add(saved)
    Collection.objects.create(user=user, name="Favorites")
    url = reverse("games:collection_edit", args=[collection.pk])

    page = client.get(url)
    clash = client.post(url, {"name": "FAVORITES"})
    renamed = client.post(url, {"name": "Co-op"})

    assert page.status_code == 200
    assert 'value="co-op"' in page.content.decode()
    assert clash.status_code == 200
    assert "You already have a collection with that name." in clash.content.decode()
    assert renamed.status_code == 302
    assert messages_of(renamed)[-1] == "Renamed the collection to Co-op."
    collection.refresh_from_db()
    assert collection.name == "Co-op"
    assert list(collection.saved_games.all()) == [saved]


@pytest.mark.parametrize("name", ["games:collection_edit", "games:collection_delete"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_another_users_collection_is_not_found(client, user, other_user, name, method):
    client.force_login(user)
    theirs = Collection.objects.create(user=other_user, name="Theirs")

    response = getattr(client, method)(reverse(name, args=[theirs.pk]), {"name": "Mine now"})

    assert response.status_code == 404
    theirs.refresh_from_db()
    assert theirs.name == "Theirs"


def test_my_games_shows_the_users_collections_with_counts_for_the_open_tab(
    client, user, other_user
):
    client.force_login(user)
    hades = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    celeste = SavedGame.objects.create(user=user, game=make_game("2", "Celeste"))
    portal = SavedGame.objects.create(user=user, game=make_game("3", "Portal"))
    portal.mark_obtained()
    coop = Collection.objects.create(user=user, name="Co-op")
    coop.saved_games.add(hades, celeste, portal)
    Collection.objects.create(user=user, name="Empty")
    Collection.objects.create(user=user, name="arcade")
    Collection.objects.create(user=other_user, name="Their secret list")

    wishlist = unescape(client.get(reverse("games:my_games")).content.decode())
    obtained = unescape(client.get(reverse("games:my_games") + "?tab=obtained").content.decode())

    # Sorted by name, ignoring case.
    assert re.findall(r">([^<>]+) · \d+</a>", wishlist) == ["arcade", "Co-op", "Empty"]
    assert "Co-op · 2" in wishlist
    assert "Empty · 0" in wishlist
    assert "Co-op · 1" in obtained
    assert "Their secret list" not in wishlist
    assert f'href="{reverse("games:collection_edit", args=[coop.pk])}' in wishlist
    assert "＋ New collection" in wishlist


def test_cards_show_collection_chips_in_both_tabs(client, user):
    client.force_login(user)
    hades = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    portal = SavedGame.objects.create(user=user, game=make_game("2", "Portal"))
    portal.mark_obtained()
    Collection.objects.create(user=user, name="Co-op").saved_games.add(hades, portal)
    Collection.objects.create(user=user, name="Favorites").saved_games.add(portal)

    wishlist = client.get(reverse("games:my_games")).content.decode()
    obtained = client.get(reverse("games:my_games") + "?tab=obtained").content.decode()

    assert wishlist.count('data-testid="collection-chip"') == 1
    assert obtained.count('data-testid="collection-chip"') == 2


def test_collection_links_survive_both_state_changes(user):
    saved = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    coop = Collection.objects.create(user=user, name="Co-op")
    coop.saved_games.add(saved)

    saved.mark_obtained()
    assert list(saved.collections.all()) == [coop]
    saved.mark_wishlist()
    assert list(saved.collections.all()) == [coop]


def test_removing_a_saved_game_drops_only_its_collection_links(client, user):
    client.force_login(user)
    hades = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    celeste = SavedGame.objects.create(user=user, game=make_game("2", "Celeste"))
    coop = Collection.objects.create(user=user, name="Co-op")
    coop.saved_games.add(hades, celeste)

    client.post(reverse("games:saved_game_delete", args=[hades.pk]))

    assert list(coop.saved_games.all()) == [celeste]


def test_deleting_a_user_deletes_their_collections(user, other_user):
    Collection.objects.create(user=user, name="Mine")
    Collection.objects.create(user=other_user, name="Theirs")

    user.delete()

    assert list(Collection.objects.values_list("name", flat=True)) == ["Theirs"]


@pytest.mark.parametrize("renaming", [False, True])
def test_a_duplicate_that_slips_past_the_form_check_is_still_a_form_error(
    client, user, monkeypatch, renaming
):
    # Two requests at once can both pass clean_name; the database constraint catches the second.
    client.force_login(user)
    Collection.objects.create(user=user, name="Co-op")
    monkeypatch.setattr(CollectionForm, "clean_name", lambda form: form.cleaned_data["name"])
    if renaming:
        mine = Collection.objects.create(user=user, name="Favorites")
        url = reverse("games:collection_edit", args=[mine.pk])
    else:
        url = reverse("games:collection_create")

    response = client.post(url, {"name": "co-op"})

    assert response.status_code == 200
    html = unescape(response.content.decode())
    assert "You already have a collection with that name." in html
    assert sorted(Collection.objects.values_list("name", flat=True)) == (
        ["Co-op", "Favorites"] if renaming else ["Co-op"]
    )
    if renaming:
        assert "Rename Favorites" in html


def test_move_back_confirmation_says_collections_are_kept(client, user):
    client.force_login(user)
    saved = SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    saved.mark_obtained()

    html = client.get(reverse("games:unobtain_saved_game", args=[saved.pk])).content.decode()

    assert "Your notes and collections are kept" in html
