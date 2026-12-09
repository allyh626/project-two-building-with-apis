import re
from decimal import Decimal
from html import unescape

import pytest
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from games.models import Game, PriceSnapshot, SavedGame
from games.tests.test_my_games import make_game


def saved_game_for(username="player", cheapshark_id="1", title="Hades"):
    user = get_user_model().objects.get(username=username)
    return SavedGame.objects.create(user=user, game=make_game(cheapshark_id, title))


def messages_of(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_editing_priority_and_notes_saves_them_and_says_so(logged_in_client):
    saved = saved_game_for()
    url = reverse("games:saved_game_detail", args=[saved.pk])

    response = logged_in_client.post(
        url, {"priority": "3", "notes": "Wait for under $10.\nCo-op with Sam."}
    )

    assert response.status_code == 302
    assert response["Location"] == url
    saved.refresh_from_db()
    assert saved.priority == SavedGame.Priority.HIGH
    assert saved.notes == "Wait for under $10.\nCo-op with Sam."
    assert messages_of(response) == ["Saved your changes to Hades."]


def test_removing_needs_the_confirmation_page_and_keeps_the_game_and_its_history(
    logged_in_client,
):
    saved = saved_game_for()
    game = saved.game
    PriceSnapshot.objects.create(
        game=game,
        price=game.current_price,
        retail_price=game.retail_price,
        store_id="1",
        deal_id="deal",
        fetched_at=timezone.now(),
    )
    url = reverse("games:saved_game_delete", args=[saved.pk])

    # Opening the page only asks: it warns what will be lost and deletes nothing.
    confirm_page = logged_in_client.get(url)

    assert confirm_page.status_code == 200
    html = unescape(confirm_page.content.decode())
    assert "Remove Hades from your list?" in html
    assert "Your notes, rating and collection links for this game will be lost." in html
    assert f'<form method="post" action="{url}"' in html
    assert SavedGame.objects.filter(pk=saved.pk).exists()

    # Confirming removes only the SavedGame.
    response = logged_in_client.post(url)

    assert response.status_code == 302
    assert response["Location"] == reverse("games:my_games") + "?tab=wishlist"
    assert messages_of(response) == ["Removed Hades from your list."]
    assert not SavedGame.objects.filter(pk=saved.pk).exists()
    assert Game.objects.filter(pk=game.pk).exists()
    assert game.snapshots.count() == 1


DEAL_ID = "6Rm%2FQ2%2FyD%2BoaiSPjW0X1Zc9zNWoWvRSpAz1NLgK2Yfg%3D"  # as CheapShark sends it


@pytest.mark.parametrize("page", ["games:my_games", "games:saved_game_detail"])
def test_card_and_detail_show_the_deal_and_buy_through_cheapshark(logged_in_client, page):
    saved = saved_game_for(title="Portal")
    Game.objects.filter(pk=saved.game.pk).update(
        current_price=Decimal("1.99"),
        retail_price=Decimal("9.99"),
        current_store_id="7",
        current_deal_id=DEAL_ID,
    )
    args = [saved.pk] if page == "games:saved_game_detail" else []

    html = unescape(logged_in_client.get(reverse(page, args=args)).content.decode())

    assert "$1.99" in html
    assert '<span class="line-through' in html and "$9.99</span>" in html
    assert "−80%" in html
    assert "GOG" in html
    # The deal ID is already percent-encoded, so it goes into the link unchanged.
    assert f'href="https://www.cheapshark.com/redirect?dealID={DEAL_ID}"' in html
    assert "Buy at GOG" in html


def test_detail_form_shows_the_current_priority_notes_and_a_remove_link(logged_in_client):
    saved = saved_game_for()
    SavedGame.objects.filter(pk=saved.pk).update(
        priority=SavedGame.Priority.LOW, notes="Wait for <$5 & co-op"
    )

    html = logged_in_client.get(
        reverse("games:saved_game_detail", args=[saved.pk])
    ).content.decode()

    [checked] = re.findall(r'<input type="radio"[^>]*\bchecked\b[^>]*>', html)
    assert 'value="1"' in checked and 'aria-label="Low"' in checked
    # Notes are escaped inside the textarea, so they can't break out of it.
    assert ">Wait for &lt;$5 &amp; co-op</textarea>" in html
    assert f'href="{reverse("games:saved_game_delete", args=[saved.pk])}"' in html


def test_an_invalid_priority_saves_nothing_and_shows_the_form_error(logged_in_client):
    saved = saved_game_for()
    url = reverse("games:saved_game_detail", args=[saved.pk])

    response = logged_in_client.post(url, {"priority": "7", "notes": "changed"})

    assert response.status_code == 200
    saved.refresh_from_db()
    assert (saved.priority, saved.notes) == (SavedGame.Priority.MEDIUM, "")
    assert "Select a valid choice." in response.content.decode()
    assert messages_of(response) == []


def test_a_missing_priority_is_rejected(logged_in_client):
    saved = saved_game_for()
    url = reverse("games:saved_game_detail", args=[saved.pk])

    response = logged_in_client.post(url, {"notes": "changed"})

    assert response.status_code == 200
    saved.refresh_from_db()
    assert (saved.priority, saved.notes) == (SavedGame.Priority.MEDIUM, "")
    assert "This field is required." in response.content.decode()


def test_clearing_notes_stores_an_empty_string(logged_in_client):
    saved = saved_game_for()
    SavedGame.objects.filter(pk=saved.pk).update(notes="old")

    logged_in_client.post(
        reverse("games:saved_game_detail", args=[saved.pk]), {"priority": "2", "notes": ""}
    )

    saved.refresh_from_db()
    assert saved.notes == ""


@pytest.fixture
def theirs(db):
    get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")
    return saved_game_for(username="other", cheapshark_id="2", title="Celeste")


def test_editing_another_users_saved_game_returns_404(logged_in_client, theirs):
    response = logged_in_client.post(
        reverse("games:saved_game_detail", args=[theirs.pk]), {"priority": "3", "notes": "mine"}
    )

    assert response.status_code == 404
    theirs.refresh_from_db()
    assert (theirs.priority, theirs.notes) == (SavedGame.Priority.MEDIUM, "")


@pytest.mark.parametrize("method", ["get", "post"])
def test_removing_another_users_saved_game_returns_404(logged_in_client, theirs, method):
    response = getattr(logged_in_client, method)(
        reverse("games:saved_game_delete", args=[theirs.pk])
    )

    assert response.status_code == 404
    assert SavedGame.objects.filter(pk=theirs.pk).exists()
    assert "Celeste" not in response.content.decode()


def test_removing_twice_returns_404(logged_in_client):
    saved = saved_game_for()
    url = reverse("games:saved_game_delete", args=[saved.pk])
    logged_in_client.post(url)

    assert logged_in_client.post(url).status_code == 404


def test_a_full_price_game_shows_no_discount_or_strikethrough(logged_in_client):
    saved = saved_game_for()
    Game.objects.filter(pk=saved.game.pk).update(
        current_price=Decimal("19.99"), retail_price=Decimal("19.99"), current_store_id="99"
    )

    for url in (
        reverse("games:my_games"),
        reverse("games:saved_game_detail", args=[saved.pk]),
    ):
        html = unescape(logged_in_client.get(url).content.decode())
        assert "line-through" not in html
        assert "−" not in html.split("<main", 1)[1]
        assert "Buy at Store #99" in html


def test_a_game_with_no_deal_id_shows_no_buy_button(logged_in_client):
    saved = saved_game_for()
    Game.objects.filter(pk=saved.game.pk).update(current_deal_id="")

    for url in (
        reverse("games:my_games"),
        reverse("games:saved_game_detail", args=[saved.pk]),
    ):
        html = logged_in_client.get(url).content.decode()
        assert "Buy at" not in html
        assert "redirect?dealID" not in html


def test_a_price_above_retail_is_not_called_full_price(logged_in_client):
    saved = saved_game_for()
    Game.objects.filter(pk=saved.game.pk).update(
        current_price=Decimal("24.99"), retail_price=Decimal("19.99")
    )

    url = reverse("games:saved_game_detail", args=[saved.pk])
    html = logged_in_client.get(url).content.decode()

    assert "Full price" not in html
    assert "Now above retail" in html


def test_an_obtained_game_cannot_be_given_a_priority(logged_in_client):
    saved = saved_game_for()
    saved.mark_obtained()
    url = reverse("games:saved_game_detail", args=[saved.pk])

    page = logged_in_client.get(url).content.decode()
    response = logged_in_client.post(
        url, {"priority": "3", "completion_status": "in_progress", "notes": "changed"}
    )

    assert 'name="priority"' not in page
    assert response.status_code == 302
    saved.refresh_from_db()
    assert (saved.priority, saved.completion_status, saved.notes) == (
        None,
        SavedGame.CompletionStatus.IN_PROGRESS,
        "changed",
    )
