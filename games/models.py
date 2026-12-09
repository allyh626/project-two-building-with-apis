"""Models for GameWish."""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models

from . import stores

# "Near all-time low" means at most this many times the historical low (10% above it).
NEAR_LOW_FACTOR = Decimal("1.10")


class Game(models.Model):
    """One PC game, shared by every user who saves it.

    The latest cheapest deal is stored here so list filters and sorts need no subqueries.
    """

    class LowSource(models.TextChoices):
        ITAD = "itad", "IsThereAnyDeal"
        CHEAPSHARK = "cheapshark", "CheapShark"

    cheapshark_id = models.CharField(max_length=20, unique=True)
    steam_app_id = models.CharField(max_length=20, blank=True)
    # Blank until the game is matched to IsThereAnyDeal; matching is retried later.
    itad_id = models.CharField(max_length=64, blank=True)
    title = models.CharField(max_length=255)
    thumbnail = models.URLField(max_length=500, blank=True)
    current_price = models.DecimalField(max_digits=8, decimal_places=2)
    retail_price = models.DecimalField(max_digits=8, decimal_places=2)
    current_store_id = models.CharField(max_length=10)
    current_deal_id = models.CharField(max_length=200)
    price_updated_at = models.DateTimeField()
    # The lowest price the game has ever had, and which provider said so. Null when unknown.
    historical_low = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    historical_low_date = models.DateTimeField(null=True, blank=True)
    historical_low_source = models.CharField(max_length=10, choices=LowSource, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    @property
    def store_name(self):
        return stores.store_name(self.current_store_id)

    @property
    def buy_url(self):
        return stores.buy_url(self.current_deal_id)

    @property
    def discount_percent(self):
        """Whole-percent discount from retail, 0 when the game isn't below retail."""
        if self.retail_price <= 0 or self.current_price >= self.retail_price:
            return 0
        saving = (self.retail_price - self.current_price) / self.retail_price * 100
        percent = int(saving.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        # Only a free game is 100% off, however close a cheap one rounds.
        return min(percent, 99) if self.current_price > 0 else percent

    @property
    def low_badge(self):
        """ "all_time" at or below the historical low, "near" up to 10% above it, else ""."""
        if self.historical_low is None or self.current_price is None:
            return ""
        if self.current_price <= self.historical_low:
            return "all_time"
        if self.current_price <= self.historical_low * NEAR_LOW_FACTOR:
            return "near"
        return ""

    @property
    def price_change(self):
        """The latest snapshot's price minus the one before it, or None with fewer than two.
        Uses prefetched snapshots when the list view prefetched them."""
        recent = self.snapshots.all()[:2]
        if len(recent) < 2:
            return None
        return recent[0].price - recent[1].price

    def price_history(self):
        """Snapshots newest first, each with `change` set to its price minus the previous
        snapshot's (None on the oldest, which has nothing to compare with)."""
        snapshots = list(self.snapshots.all())
        for newer, older in zip(snapshots, snapshots[1:], strict=False):
            newer.change = newer.price - older.price
        if snapshots:
            snapshots[-1].change = None
        return snapshots


class PriceSnapshot(models.Model):
    """The cheapest deal across stores for a Game at one moment."""

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="snapshots")
    price = models.DecimalField(max_digits=8, decimal_places=2)
    retail_price = models.DecimalField(max_digits=8, decimal_places=2)
    store_id = models.CharField(max_length=10)
    deal_id = models.CharField(max_length=200)
    fetched_at = models.DateTimeField()

    class Meta:
        ordering = ["-fetched_at", "-pk"]
        get_latest_by = ["fetched_at", "pk"]

    def __str__(self):
        return f"{self.game} ${self.price} at {self.fetched_at:%Y-%m-%d %H:%M}"

    @property
    def store_name(self):
        return stores.store_name(self.store_id)


class SavedGame(models.Model):
    """One user's record of one game, on their wishlist or obtained."""

    class State(models.TextChoices):
        WISHLIST = "wishlist", "Wishlist"
        OBTAINED = "obtained", "Obtained"

    class Priority(models.IntegerChoices):
        HIGH = 3, "High"
        MEDIUM = 2, "Medium"
        LOW = 1, "Low"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_games"
    )
    game = models.ForeignKey(Game, on_delete=models.PROTECT, related_name="saved_by")
    state = models.CharField(max_length=10, choices=State, default=State.WISHLIST)
    notes = models.TextField(blank=True, default="")
    # Only wishlist games have a priority; null once a game is obtained (Phase 7).
    priority = models.PositiveSmallIntegerField(
        choices=Priority, default=Priority.MEDIUM, null=True, blank=True
    )
    date_added = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-priority", "-date_added"]
        constraints = [
            models.UniqueConstraint(fields=["user", "game"], name="unique_saved_game_per_user"),
        ]

    def __str__(self):
        return f"{self.game} ({self.get_state_display()}) for {self.user}"
