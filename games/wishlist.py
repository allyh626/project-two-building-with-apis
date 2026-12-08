"""Saving games to a user's list. Shared by the pages and (later) the API."""

import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import services
from .models import Game, PriceSnapshot, SavedGame

CHEAPSHARK_ID_PATTERN = re.compile(r"[0-9]{1,20}")
# A game's prices are fetched from CheapShark at most once in this interval.
REFRESH_INTERVAL = timedelta(minutes=15)


class InvalidGameId(ValueError):
    """The game ID isn't a CheapShark game ID, so there's nothing to look up."""

    def __init__(self):
        super().__init__("That game couldn't be saved. Search for it again and try once more.")


class AlreadySaved(Exception):
    """The user already has this game in their list. `saved_game` is their existing record."""

    def __init__(self, saved_game):
        super().__init__(f"{saved_game.game.title} is already in your list.")
        self.saved_game = saved_game


def existing_saved_game(user, cheapshark_id):
    return (
        SavedGame.objects.select_related("game")
        .filter(user=user, game__cheapshark_id=cheapshark_id)
        .first()
    )


def save_game(user, cheapshark_id):
    """Save a CheapShark game to the user's wishlist and return the new SavedGame.

    Raises InvalidGameId or AlreadySaved without calling CheapShark. If another user's save
    updated the shared Game within REFRESH_INTERVAL, it is reused without calling CheapShark.
    Otherwise fetches trusted details from CheapShark first (raises services.ApiError if that
    fails, before anything is written). Then, in one transaction, creates or updates the shared
    Game, records a PriceSnapshot of the cheapest deal (for a known Game, only if the price
    changed), and creates the SavedGame with its defaults.
    """
    if not isinstance(cheapshark_id, str) or not CHEAPSHARK_ID_PATTERN.fullmatch(cheapshark_id):
        raise InvalidGameId()
    if existing := existing_saved_game(user, cheapshark_id):
        raise AlreadySaved(existing)
    now = timezone.now()
    fresh_game = Game.objects.filter(
        cheapshark_id=cheapshark_id, price_updated_at__gt=now - REFRESH_INTERVAL
    ).first()
    details = None if fresh_game else services.lookup_game(cheapshark_id)
    try:
        if fresh_game:
            with transaction.atomic():
                return SavedGame.objects.create(user=user, game=fresh_game)
        return record_save(user, details, now)
    except IntegrityError:
        # A second request saved the same game between the check above and this write.
        if existing := existing_saved_game(user, cheapshark_id):
            raise AlreadySaved(existing) from None
        raise


def record_save(user, details, now):
    cheapest = details["cheapest"]
    with transaction.atomic():
        game, _ = Game.objects.update_or_create(
            cheapshark_id=details["id"],
            defaults={
                "steam_app_id": details["steam_app_id"],
                "title": details["title"],
                "thumbnail": details["thumbnail"],
                "current_price": cheapest["price"],
                "retail_price": cheapest["retail_price"],
                "current_store_id": cheapest["store_id"],
                "current_deal_id": cheapest["deal_id"],
                "price_updated_at": now,
            },
        )
        latest = game.snapshots.first()
        if latest is None or latest.price != cheapest["price"]:
            PriceSnapshot.objects.create(
                game=game,
                price=cheapest["price"],
                retail_price=cheapest["retail_price"],
                store_id=cheapest["store_id"],
                deal_id=cheapest["deal_id"],
                fetched_at=now,
            )
        return SavedGame.objects.create(user=user, game=game)
