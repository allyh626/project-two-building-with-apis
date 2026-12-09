"""Saving games to a user's list. Shared by the pages and (later) the API."""

import logging
import re
from dataclasses import dataclass
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import services
from .models import Game, PriceSnapshot, SavedGame

logger = logging.getLogger(__name__)

CHEAPSHARK_ID_PATTERN = re.compile(r"[0-9]{1,20}")
# A game's prices are fetched from CheapShark at most once in this interval.
REFRESH_INTERVAL = timedelta(minutes=15)


class InvalidGameId(ValueError):
    """The game ID isn't a CheapShark game ID, so there's nothing to look up."""

    def __init__(self):
        super().__init__("That game couldn't be saved. Search for it again and try once more.")


@dataclass
class SaveResult:
    """A new SavedGame, plus a warning for the user when IsThereAnyDeal couldn't be used."""

    saved_game: SavedGame
    warning: str = ""


@dataclass
class ItadResult:
    """What IsThereAnyDeal said about a game: its ID ("" when unmatched) and lowest-ever price
    ({"price", "date"} or None). `error` is set when ITAD failed part-way."""

    itad_id: str = ""
    low: dict | None = None
    error: services.ApiError | None = None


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
    """Save a CheapShark game to the user's wishlist and return a SaveResult.

    Raises InvalidGameId or AlreadySaved without calling CheapShark. If another user's save
    updated the shared Game within REFRESH_INTERVAL, it is reused without calling CheapShark.
    Otherwise fetches trusted details from CheapShark first (raises services.ApiError if that
    fails, before anything is written), then asks IsThereAnyDeal for the historical low (an ITAD
    failure only adds a warning). Then, in one transaction, creates or updates the shared Game,
    records a PriceSnapshot of the cheapest deal (for a known Game, only if the price changed),
    and creates the SavedGame with its defaults.
    """
    if not isinstance(cheapshark_id, str) or not CHEAPSHARK_ID_PATTERN.fullmatch(cheapshark_id):
        raise InvalidGameId()
    if existing := existing_saved_game(user, cheapshark_id):
        raise AlreadySaved(existing)
    fresh_game = Game.objects.filter(
        cheapshark_id=cheapshark_id, price_updated_at__gt=timezone.now() - REFRESH_INTERVAL
    ).first()
    if fresh_game:
        saved = write_once_more_on_conflict(
            user, cheapshark_id, lambda: create_saved_game(user, fresh_game)
        )
        return SaveResult(saved)
    details = services.lookup_game(cheapshark_id)
    # Timestamp the moment the price was seen, after a lookup that may take seconds.
    fetched_at = timezone.now()
    known_itad_id = (
        Game.objects.filter(cheapshark_id=cheapshark_id).values_list("itad_id", flat=True).first()
    )
    details["itad"] = fetch_itad(details, known_itad_id or "")
    saved = write_once_more_on_conflict(
        user, cheapshark_id, lambda: record_save(user, details, fetched_at)
    )
    return SaveResult(saved, itad_warning(details["itad"].error, saved.game))


def fetch_itad(details, known_itad_id):
    """Match the game to IsThereAnyDeal (unless it already is) and fetch its lowest-ever price.
    Never raises: an ITAD failure is returned in the result. Skipped without an ITAD key."""
    result = ItadResult(itad_id=known_itad_id)
    if not services.itad_key():
        return result
    try:
        if not result.itad_id:
            result.itad_id = services.find_itad_id(details["steam_app_id"], details["title"]) or ""
        if result.itad_id:
            result.low = services.itad_history_low(result.itad_id)
    except services.ApiError as exc:
        # No exc_info: the chained request error can include the URL, which holds the API key.
        logger.warning(
            "IsThereAnyDeal failed for CheapShark game %s: %s %s", details["id"], exc, exc.detail
        )
        result.error = exc
    return result


def itad_warning(error, game):
    """The warning to show when ITAD failed, saying which historical low is shown instead."""
    if error is None:
        return ""
    if game.historical_low_source == Game.LowSource.ITAD:
        shown = ", so the last one found there is shown."
    elif game.historical_low_source == Game.LowSource.CHEAPSHARK:
        shown = ", so CheapShark's is shown."
    else:
        shown = "."
    return f"{error} The lowest-ever price couldn't be updated from IsThereAnyDeal{shown}"


def write_once_more_on_conflict(user, cheapshark_id, write):
    """Run `write`. If a request running at the same moment wins a unique constraint first:
    when it saved this user's game, raise AlreadySaved; when it only created the shared Game
    (another user saving the same new game), try once more, now updating that Game."""
    for attempt in range(2):
        try:
            return write()
        except IntegrityError:
            if existing := existing_saved_game(user, cheapshark_id):
                raise AlreadySaved(existing) from None
            if attempt == 1:
                raise


def create_saved_game(user, game):
    with transaction.atomic():
        return SavedGame.objects.create(user=user, game=game)


def record_save(user, details, fetched_at):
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
                "price_updated_at": fetched_at,
            },
        )
        apply_historical_low(game, details)
        latest = game.snapshots.first()
        if latest is None or latest.price != cheapest["price"]:
            PriceSnapshot.objects.create(
                game=game,
                price=cheapest["price"],
                retail_price=cheapest["retail_price"],
                store_id=cheapest["store_id"],
                deal_id=cheapest["deal_id"],
                fetched_at=fetched_at,
            )
        return SavedGame.objects.create(user=user, game=game)


def apply_historical_low(game, details):
    """Store the historical low: ITAD's when it gave one, else CheapShark's lowest-ever price.
    A stored low is never cleared, and a low ITAD gave earlier is only ever replaced by a new
    one from ITAD, so ITAD failing, having no low, or having no key configured never swaps it
    for CheapShark's."""
    itad = details["itad"]
    if itad.itad_id:
        game.itad_id = itad.itad_id
    if itad.low:
        low, source = itad.low, Game.LowSource.ITAD
    elif game.historical_low_source == Game.LowSource.ITAD:
        game.save(update_fields=["itad_id"])
        return
    elif details["lowest_ever"]:
        low, source = details["lowest_ever"], Game.LowSource.CHEAPSHARK
    else:
        # Neither provider gave a low this time: keep whatever is stored.
        game.save(update_fields=["itad_id"])
        return
    game.historical_low = low["price"]
    game.historical_low_date = low["date"]
    game.historical_low_source = source
    game.save(
        update_fields=["itad_id", "historical_low", "historical_low_date", "historical_low_source"]
    )
