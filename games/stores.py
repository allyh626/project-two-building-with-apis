"""CheapShark store names and Buy links.

Store names come from CheapShark's /stores list (checked 2026-12-08). They are kept here
instead of fetched, so pages need no provider call and still work when CheapShark is down.
"""

from urllib.parse import quote, unquote

CHEAPSHARK_REDIRECT = "https://www.cheapshark.com/redirect?dealID="

STORE_NAMES = {
    "1": "Steam",
    "2": "GamersGate",
    "3": "GreenManGaming",
    "4": "Amazon",
    "5": "GameStop",
    "6": "Direct2Drive",
    "7": "GOG",
    "8": "Origin",
    "9": "Get Games",
    "10": "Shiny Loot",
    "11": "Humble Store",
    "12": "Desura",
    "13": "Uplay",
    "14": "IndieGameStand",
    "15": "Fanatical",
    "16": "Gamesrocket",
    "17": "Games Republic",
    "18": "SilaGames",
    "19": "Playfield",
    "20": "ImperialGames",
    "21": "WinGameStore",
    "22": "FunStockDigital",
    "23": "GameBillet",
    "24": "Voidu",
    "25": "Epic Games Store",
    "26": "Razer Game Store",
    "27": "Gamesplanet",
    "28": "Gamesload",
    "29": "2Game",
    "30": "IndieGala",
    "31": "Blizzard Shop",
    "32": "AllYouPlay",
    "33": "DLGamer",
    "34": "Noctre",
    "35": "DreamGame",
}


def store_name(store_id):
    """The store's name, or "Store #<id>" for a store added after this list was written."""
    return STORE_NAMES.get(str(store_id), f"Store #{store_id}")


def buy_url(deal_id):
    """CheapShark's redirect link for a deal, or "" when there is no deal ID to link to.
    CheapShark sends deal IDs already percent-encoded; decoding then encoding once gives the
    same ID either way, never a double-encoded one."""
    if not deal_id:
        return ""
    return CHEAPSHARK_REDIRECT + quote(unquote(deal_id), safe="")
