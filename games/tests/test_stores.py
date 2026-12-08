from decimal import Decimal

import pytest

from games import stores
from games.models import Game


@pytest.mark.parametrize(
    ("deal_id", "expected"),
    [
        # As CheapShark sends it: already percent-encoded, kept as is.
        (
            "6Rm%2FQ2%2FyD%2BoaiSPjW0X1Zc9zNWoWvRSpAz1NLgK2Yfg%3D",
            "6Rm%2FQ2%2FyD%2BoaiSPjW0X1Zc9zNWoWvRSpAz1NLgK2Yfg%3D",
        ),
        # A raw ID is encoded once.
        ("6Rm/Q2/yD+oai=", "6Rm%2FQ2%2FyD%2Boai%3D"),
        # Nothing in an ID can add another query parameter.
        ('x&url="evil"', "x%26url%3D%22evil%22"),
    ],
)
def test_buy_url_goes_through_cheapshark_redirect_with_the_deal_id(deal_id, expected):
    assert stores.buy_url(deal_id) == f"https://www.cheapshark.com/redirect?dealID={expected}"


def test_an_empty_deal_id_gives_no_buy_link():
    assert stores.buy_url("") == ""


def test_store_names_with_a_fallback_for_unknown_stores():
    assert stores.store_name("1") == "Steam"
    assert stores.store_name("7") == "GOG"
    assert stores.store_name("99") == "Store #99"


@pytest.mark.parametrize(
    ("price", "retail", "discount"),
    [
        ("1.99", "9.99", 80),
        ("7.50", "10.00", 25),
        ("9.95", "10.00", 1),  # 0.5% rounds half up
        ("9.96", "10.00", 0),
        ("0.00", "19.99", 100),
        ("0.01", "19.99", 99),  # 99.95% off still costs money, so never shown as 100%
        ("19.99", "19.99", 0),
        ("24.99", "19.99", 0),  # above retail is not a discount
        ("0.00", "0.00", 0),  # free game with no retail price
    ],
)
def test_discount_percent(price, retail, discount):
    game = Game(current_price=Decimal(price), retail_price=Decimal(retail))

    assert game.discount_percent == discount
