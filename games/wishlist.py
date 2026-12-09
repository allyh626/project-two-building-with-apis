"""Saving games to a user's list. Shared by the pages and (later) the API."""

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import services
from .models import Game, PriceSnapshot, SavedGame

logger = logging.getLogger(__name__)

CHEAPSHARK_ID_PATTERN = re.compile(r"[0-9]{1,20}")
# A game's prices are fetched from CheapShark at most once in this interval.
REFRESH_INTERVAL = timedelta(minutes=15)
# One refresh spends at most about this long matching unmatched games to IsThereAnyDeal (plus
# the call already running). Games left over are matched on a later refresh.
ITAD_MATCH_BUDGET_SECONDS = 10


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
        snapshot_if_changed(game, cheapest, fetched_at)
        return SavedGame.objects.create(user=user, game=game)


def snapshot_if_changed(game, cheapest, fetched_at):
    """Record a PriceSnapshot of the cheapest deal unless the latest one has the same price.
    Returns True when a snapshot was added."""
    latest = game.snapshots.first()
    if latest is not None and latest.price == cheapest["price"]:
        return False
    PriceSnapshot.objects.create(
        game=game,
        price=cheapest["price"],
        retail_price=cheapest["retail_price"],
        store_id=cheapest["store_id"],
        deal_id=cheapest["deal_id"],
        fetched_at=fetched_at,
    )
    return True


LOW_FIELDS = ["itad_id", "historical_low", "historical_low_date", "historical_low_source"]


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


@dataclass
class RefreshResult:
    """What a refresh did. `retry_at` is when every skipped game can be refreshed again."""

    refreshed: list = field(default_factory=list)
    changed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    not_listed: list = field(default_factory=list)
    retry_at: datetime | None = None
    warning: str = ""


def refresh_prices(games):
    """Refresh the current prices of `games` from CheapShark and return a RefreshResult.

    A game fetched within REFRESH_INTERVAL is skipped without calling CheapShark. The rest are
    fetched in batches of up to services.LOOKUP_BATCH_SIZE, all before anything is written, so a
    CheapShark failure (raised as services.ApiError) changes nothing. Games without an ITAD ID
    are matched again and historical lows updated; an ITAD failure only sets `warning`. Then, in
    one transaction, each Game's latest-price fields are updated, and a PriceSnapshot is added
    only when the cheapest price changed.
    """
    result = RefreshResult()
    cutoff = timezone.now() - REFRESH_INTERVAL
    due = [game for game in games if game.price_updated_at <= cutoff]
    result.skipped = [game for game in games if game.price_updated_at > cutoff]
    if not due:
        if result.skipped:
            result.retry_at = (
                max(game.price_updated_at for game in result.skipped) + REFRESH_INTERVAL
            )
        return result

    ids = [game.cheapshark_id for game in due]
    size = services.LOOKUP_BATCH_SIZE
    found = {}
    for start in range(0, len(ids), size):
        found.update(services.lookup_games(ids[start : start + size]))
    fetched_at = timezone.now()

    result.not_listed = [game for game in due if found.get(game.cheapshark_id) is None]
    listed = [game for game in due if found.get(game.cheapshark_id) is not None]
    itad_results, itad_error = refresh_itad(listed, found)
    with transaction.atomic():
        for game in listed:
            # Another refresh or save may have written this Game during the provider calls:
            # decide with what's stored now, not what was loaded before them.
            game.refresh_from_db(fields=[*LOW_FIELDS, "price_updated_at"])
            if game.price_updated_at > timezone.now() - REFRESH_INTERVAL:
                result.skipped.append(game)
                continue
            details = found[game.cheapshark_id]
            details["itad"] = itad_results[game.cheapshark_id]
            result.refreshed.append(game)
            if record_refresh(game, details, fetched_at):
                result.changed.append(game)
    if result.skipped:
        result.retry_at = max(game.price_updated_at for game in result.skipped) + REFRESH_INTERVAL
    if itad_error:
        result.warning = (
            itad_warning(itad_error, listed[0])
            if len(listed) == 1
            else f"{itad_error} Lowest-ever prices couldn't be updated from IsThereAnyDeal, so the"
            " ones found earlier (or CheapShark's) are shown."
        )
    return result


def refresh_itad(games, found):
    """Match `games` that have no ITAD ID yet, then fetch ITAD's lows for every matched game.

    Returns ({cheapshark_id: ItadResult}, the ApiError if ITAD failed, else None). ITAD is not
    called again after its first failure, and matching stops once ITAD_MATCH_BUDGET_SECONDS
    have passed, so a refresh never waits long on the optional provider; matches found before
    either are kept. Skipped without an ITAD key.
    """
    results = {game.cheapshark_id: ItadResult(itad_id=game.itad_id) for game in games}
    if not services.itad_key() or not games:
        return results, None
    deadline = time.monotonic() + ITAD_MATCH_BUDGET_SECONDS
    try:
        for game in games:
            itad = results[game.cheapshark_id]
            if not itad.itad_id and time.monotonic() < deadline:
                details = found[game.cheapshark_id]
                steam_app_id = details["steam_app_id"] or game.steam_app_id
                itad.itad_id = services.find_itad_id(steam_app_id, details["title"]) or ""
        matched = [itad for itad in results.values() if itad.itad_id]
        size = services.LOOKUP_BATCH_SIZE
        for start in range(0, len(matched), size):
            batch = matched[start : start + size]
            lows = services.itad_history_lows([itad.itad_id for itad in batch])
            for itad in batch:
                itad.low = lows.get(itad.itad_id)
    except services.ApiError as exc:
        # No exc_info: the chained request error can include the URL, which holds the API key.
        logger.warning("IsThereAnyDeal failed during a price refresh: %s %s", exc, exc.detail)
        return results, exc
    return results, None


def record_refresh(game, details, fetched_at):
    """Store a refreshed price and historical low on the Game. Returns True when the cheapest
    price changed (and a snapshot was added)."""
    cheapest = details["cheapest"]
    game.title = details["title"]
    game.thumbnail = details["thumbnail"]
    if details["steam_app_id"]:
        game.steam_app_id = details["steam_app_id"]
    game.current_price = cheapest["price"]
    game.retail_price = cheapest["retail_price"]
    game.current_store_id = cheapest["store_id"]
    game.current_deal_id = cheapest["deal_id"]
    game.price_updated_at = fetched_at
    game.save(
        update_fields=[
            "title",
            "thumbnail",
            "steam_app_id",
            "current_price",
            "retail_price",
            "current_store_id",
            "current_deal_id",
            "price_updated_at",
        ]
    )
    apply_historical_low(game, details)
    return snapshot_if_changed(game, cheapest, fetched_at)
