from decimal import Decimal

import pytest

from games.models import Game


@pytest.mark.parametrize(
    ("current", "low", "expected"),
    [
        ("9.50", "10.00", "all_time"),  # below the low (the low is out of date)
        ("10.00", "10.00", "all_time"),  # equal to the low
        ("10.01", "10.00", "near"),  # just above it
        ("11.00", "10.00", "near"),  # exactly 10% above it
        ("11.01", "10.00", ""),  # just past 10%
        ("0.00", "0.00", "all_time"),  # free now, and the low was free
        ("0.01", "0.00", ""),  # nothing is within 10% of free
        ("5.00", None, ""),  # no historical low known
    ],
)
def test_low_badge_thresholds(current, low, expected):
    game = Game(
        current_price=Decimal(current), historical_low=Decimal(low) if low is not None else None
    )

    assert game.low_badge == expected
