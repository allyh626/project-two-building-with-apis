from decimal import Decimal
from html import unescape

import pytest
from django.contrib.auth import get_user_model
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone

from games.models import Game, SavedGame


def make_game(cheapshark_id, title, price="9.99"):
    return Game.objects.create(
        cheapshark_id=cheapshark_id,
        title=title,
        current_price=Decimal(price),
        retail_price=Decimal("19.99"),
        current_store_id="1",
        current_deal_id="deal",
        price_updated_at=timezone.now(),
    )


@pytest.fixture
def user(logged_in_client):
    return get_user_model().objects.get(username="player")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")


def test_my_games_lists_only_the_current_users_wishlist(logged_in_client, user, other_user):
    mine = SavedGame.objects.create(user=user, game=make_game("1", "Hades", "12.49"))
    SavedGame.objects.create(user=other_user, game=make_game("2", "Celeste"))

    html = unescape(logged_in_client.get(reverse("games:my_games")).content.decode())

    assert html.count('data-testid="saved-game-card"') == 1
    assert "Hades" in html
    assert "$12.49" in html
    assert f'href="{reverse("games:saved_game_detail", args=[mine.pk])}"' in html
    assert "Celeste" not in html
    assert "Your wishlist is empty." not in html


def test_my_games_shows_an_empty_state_with_no_saved_games(logged_in_client):
    html = logged_in_client.get(reverse("games:my_games")).content.decode()

    assert "Your wishlist is empty." in html
    assert 'data-testid="saved-game-card"' not in html


def test_detail_page_shows_the_users_own_saved_game(logged_in_client, user):
    saved = SavedGame.objects.create(user=user, game=make_game("1", "Hades", "12.49"))

    response = logged_in_client.get(reverse("games:saved_game_detail", args=[saved.pk]))

    assert response.status_code == 200
    html = response.content.decode()
    assert "Hades" in html
    assert "$12.49" in html
    assert f'href="{reverse("games:my_games")}"' in html


def test_another_users_saved_game_returns_404(logged_in_client, other_user):
    theirs = SavedGame.objects.create(user=other_user, game=make_game("2", "Celeste"))

    response = logged_in_client.get(reverse("games:saved_game_detail", args=[theirs.pk]))

    assert response.status_code == 404
    assert "Celeste" not in response.content.decode()


def test_a_missing_saved_game_returns_404(logged_in_client):
    response = logged_in_client.get(reverse("games:saved_game_detail", args=[999]))

    assert response.status_code == 404


def test_nav_shows_the_users_wishlist_count(logged_in_client, user, other_user):
    SavedGame.objects.create(user=user, game=make_game("1", "Hades"))
    SavedGame.objects.create(user=user, game=make_game("2", "Celeste"))
    SavedGame.objects.create(user=other_user, game=Game.objects.get(cheapshark_id="1"))

    html = logged_in_client.get(reverse("games:my_games")).content.decode()

    assert '<span class="badge badge-sm" data-testid="wishlist-count">2</span>' in html


def test_game_with_saved_games_cannot_be_deleted(user):
    game = make_game("1", "Hades")
    SavedGame.objects.create(user=user, game=game)

    with pytest.raises(ProtectedError):
        game.delete()


def test_deleting_a_saved_game_keeps_the_game(user):
    game = make_game("1", "Hades")
    SavedGame.objects.create(user=user, game=game).delete()

    assert Game.objects.filter(pk=game.pk).exists()
