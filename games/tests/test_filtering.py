import re
from datetime import timedelta
from decimal import Decimal
from html import unescape
from urllib.parse import urlsplit

import pytest
from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from games.filtering import filter_saved_games
from games.models import Collection, Game, SavedGame


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="player", password="a-Strong-pass-123")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")


def save(user, title, *, price, retail, low=None, priority=2, notes="", **extra):
    game, _ = Game.objects.get_or_create(
        title=title,
        defaults={
            "cheapshark_id": str(Game.objects.count() + 1),
            "current_price": Decimal(price),
            "retail_price": Decimal(retail),
            "current_store_id": "1",
            "current_deal_id": "deal",
            "price_updated_at": timezone.now(),
            "historical_low": Decimal(low) if low else None,
        },
    )
    return SavedGame.objects.create(user=user, game=game, priority=priority, notes=notes, **extra)


def titles(user, **params):
    return set(ordered_titles(user, **params))


def ordered_titles(user, **params):
    query = filter_saved_games(user, QueryDict(urlencode(params)))
    return [saved.game.title for saved in query.games]


def days_ago(days):
    return timezone.now() - timedelta(days=days)


def test_wishlist_filters_alone_and_combined(user, other_user):
    # Exactly 10% above its low (near), on sale, High, in Co-op.
    hades = save(user, "Hades", price="11.00", retail="25.00", low="10.00", priority=3)
    # Not on sale, far above its low, notes mention rogue.
    save(
        user, "Celeste", price="19.99", retail="19.99", low="10.00", notes="A ROGUElike fan's pick"
    )
    # One cent past the 10% line, so not near; on sale, Low.
    save(user, "Rogue Legacy", price="11.01", retail="14.99", low="10.00", priority=1)
    # On sale, High, in Co-op, no known low.
    dead_cells = save(user, "Dead Cells", price="4.99", retail="24.99", priority=3)
    # Below its low (all-time low counts as near too), on sale.
    save(user, "Tunic", price="9.00", retail="29.99", low="10.00")
    # Matches everything, but obtained or someone else's, so never listed.
    hollow = save(user, "Hollow Knight Rogue", price="1.00", retail="14.99", low="1.00", priority=3)
    hollow.mark_obtained()
    save(other_user, "Rogue Hades", price="1.00", retail="9.99", low="1.00", priority=3)
    coop = Collection.objects.create(user=user, name="Co-op")
    coop.saved_games.set([hades, dead_cells, hollow])
    theirs = Collection.objects.create(user=other_user, name="Theirs")
    everything = {"Hades", "Celeste", "Rogue Legacy", "Dead Cells", "Tunic"}

    assert titles(user) == everything
    assert titles(user, q="rogue") == {"Celeste", "Rogue Legacy"}
    assert titles(user, collection=coop.pk) == {"Hades", "Dead Cells"}
    assert titles(user, priority=3) == {"Hades", "Dead Cells"}
    assert titles(user, on_sale=1) == {"Hades", "Rogue Legacy", "Dead Cells", "Tunic"}
    assert titles(user, near_low=1) == {"Hades", "Tunic"}

    assert titles(user, priority=3, on_sale=1, near_low=1) == {"Hades"}
    assert titles(user, q="rogue", on_sale=1) == {"Rogue Legacy"}
    assert titles(user, collection=coop.pk, near_low=1) == {"Hades"}

    # Values that aren't valid choices, or another user's collection, are ignored.
    assert titles(user, priority=9, collection="abc") == everything
    assert titles(user, collection=theirs.pk) == everything


def test_default_sorts_and_their_tie_breaks(user):
    # Wishlist: highest priority first; within a priority, the newest addition first.
    for title, priority, added in [
        ("Old High", 3, 9),
        ("New Low", 1, 1),
        ("New High", 3, 2),
        ("Old Medium", 2, 8),
        ("New Medium", 2, 3),
    ]:
        saved = save(user, title, price="9.99", retail="19.99", priority=priority)
        SavedGame.objects.filter(pk=saved.pk).update(date_added=days_ago(added))

    # Obtained: highest rating first, unrated last; equal ratings by most recently obtained.
    # Created in an order that matches neither the expected order nor its reverse.
    for title, rating, obtained in [
        ("Rated 4.5 earlier", "4.5", 9),
        ("Rated 3", "3.0", 5),
        ("Rated 4.5 later", "4.5", 4),
        ("Unrated recent", None, 1),
    ]:
        saved = save(user, title, price="9.99", retail="19.99")
        saved.mark_obtained()
        SavedGame.objects.filter(pk=saved.pk).update(
            rating=Decimal(rating) if rating else None, date_obtained=days_ago(obtained)
        )

    wishlist = ["New High", "Old High", "New Medium", "Old Medium", "New Low"]
    obtained = ["Rated 4.5 later", "Rated 4.5 earlier", "Rated 3", "Unrated recent"]

    assert ordered_titles(user) == wishlist
    assert ordered_titles(user, tab="obtained") == obtained
    # An unknown sort, or one that belongs to the other tab, falls back to the default.
    assert ordered_titles(user, sort="nonsense") == wishlist
    assert ordered_titles(user, tab="obtained", sort="price") == obtained


def page_links(html):
    """The query string of every pagination link, parsed."""
    tags = re.findall(r'<a\b[^>]*data-testid="page-link"[^>]*>', html)
    return [QueryDict(urlsplit(re.search(r'href="([^"]*)"', tag)[1]).query) for tag in tags]


def test_my_games_pages_ten_at_a_time_and_keeps_filters(client, user):
    client.force_login(user)
    for number in range(1, 13):
        save(user, f"On sale {number:02}", price="4.99", retail="19.99")
    save(user, "Full price", price="19.99", retail="19.99")
    url = reverse("games:my_games")

    first = unescape(client.get(url, {"tab": "wishlist", "on_sale": "1"}).content.decode())

    assert first.count('data-testid="saved-game-card"') == 10
    assert "Showing 1–10 of 12" in first
    assert "Full price" not in first

    second = unescape(
        client.get(url, {"tab": "wishlist", "on_sale": "1", "page": "2"}).content.decode()
    )

    assert second.count('data-testid="saved-game-card"') == 2
    assert "Showing 11–12 of 12" in second
    # Every page link keeps the filter, and one leads back to page 1.
    links = page_links(second)
    assert links
    assert all(link.get("on_sale") == "1" and link.get("tab") == "wishlist" for link in links)
    assert "1" in [link.get("page") for link in links]

    # A page past the end shows the last page; a page that isn't a number shows the first.
    past_end = client.get(url, {"on_sale": "1", "page": "99"})

    assert past_end.status_code == 200
    assert "Showing 11–12 of 12" in unescape(past_end.content.decode())
    assert "Showing 1–10 of 12" in unescape(
        client.get(url, {"on_sale": "1", "page": "abc"}).content.decode()
    )


def test_other_wishlist_sorts(user):
    for title, price, retail, added in [
        ("beta", "5.00", "10.00", 3),  # 50% off
        ("Alpha", "15.00", "20.00", 1),  # 25% off
        ("Gamma", "2.00", "2.00", 2),  # full price
        ("Delta", "8.00", "40.00", 4),  # 80% off
    ]:
        saved = save(user, title, price=price, retail=retail)
        SavedGame.objects.filter(pk=saved.pk).update(date_added=days_ago(added))

    assert ordered_titles(user, sort="price") == ["Gamma", "beta", "Delta", "Alpha"]
    assert ordered_titles(user, sort="discount") == ["Delta", "beta", "Alpha", "Gamma"]
    # Title ignores case.
    assert ordered_titles(user, sort="title") == ["Alpha", "beta", "Delta", "Gamma"]
    assert ordered_titles(user, sort="added") == ["Alpha", "Gamma", "beta", "Delta"]


def test_obtained_filters_and_sorts(user):
    for title, rating, status, obtained in [
        ("Zelda-like", "4.0", "completed", 3),
        ("arcade", "4.5", "in_progress", 1),
        ("Puzzle", "3.5", "completed", 2),
        ("Unrated", None, "not_started", 4),
    ]:
        saved = save(user, title, price="9.99", retail="19.99")
        saved.mark_obtained()
        SavedGame.objects.filter(pk=saved.pk).update(
            rating=Decimal(rating) if rating else None,
            completion_status=status,
            date_obtained=days_ago(obtained),
        )
    # A wishlist-only filter is ignored on the obtained tab.
    obtained = {"tab": "obtained"}

    assert titles(user, **obtained, status="completed") == {"Zelda-like", "Puzzle"}
    assert titles(user, **obtained, min_rating="4") == {"Zelda-like", "arcade"}
    assert titles(user, **obtained, min_rating="3.5", status="completed") == {
        "Zelda-like",
        "Puzzle",
    }
    assert titles(user, **obtained, priority=3, on_sale=1) == {
        "Zelda-like",
        "arcade",
        "Puzzle",
        "Unrated",
    }
    # Values that aren't valid are ignored: a rating off the half steps, an unknown status.
    assert len(titles(user, **obtained, min_rating="3.3", status="beaten")) == 4

    assert ordered_titles(user, **obtained, sort="title") == [
        "arcade",
        "Puzzle",
        "Unrated",
        "Zelda-like",
    ]
    assert ordered_titles(user, **obtained, sort="obtained") == [
        "arcade",
        "Puzzle",
        "Zelda-like",
        "Unrated",
    ]


def test_filtered_query_reports_its_cleaned_values(user):
    query = filter_saved_games(
        user, QueryDict("tab=wishlist&q=+hades+&priority=x&on_sale=1&sort=priority&page=3")
    )

    # Junk and defaults are dropped; the tab is always kept.
    assert query.params == {"tab": "wishlist", "q": "hades", "on_sale": True}
    assert query.sort == "priority"
    assert query.is_filtered
    assert not filter_saved_games(user, QueryDict("sort=title")).is_filtered


def test_my_games_returns_to_the_same_filters_from_a_detail_page(client, user):
    client.force_login(user)
    for number in range(1, 13):
        save(user, f"On sale {number:02}", price="4.99", retail="19.99")
    saved = save(user, "Full price", price="19.99", retail="19.99")
    list_query = "tab=wishlist&q=on+sale&on_sale=1&sort=title&page=2"

    client.get(f"{reverse('games:my_games')}?{list_query}")
    on_page_two = SavedGame.objects.get(game__title="On sale 12")
    detail = unescape(
        client.get(reverse("games:saved_game_detail", args=[on_page_two.pk])).content.decode()
    )
    back = re.search(r'<a href="([^"]*)" data-testid="back-to-list"', detail)[1]

    assert QueryDict(urlsplit(back).query) == QueryDict(list_query)
    returned = unescape(client.get(back).content.decode())
    assert "Showing 11–12 of 12" in returned
    assert "On sale 12" in returned

    # Removing a game also returns to the remembered list; the other tab starts fresh.
    response = client.post(reverse("games:saved_game_delete", args=[on_page_two.pk]))
    assert response["Location"] == back
    saved.mark_obtained()
    obtained_detail = client.get(reverse("games:saved_game_detail", args=[saved.pk]))
    assert 'href="/my-games/?tab=obtained" data-testid="back-to-list"' in (
        obtained_detail.content.decode()
    )


def test_my_games_controls_keep_the_other_settings(client, user):
    client.force_login(user)
    hades = save(user, "Hades", price="4.99", retail="19.99", priority=3)
    save(user, "Celeste", price="19.99", retail="19.99")
    coop = Collection.objects.create(user=user, name="Co-op")
    coop.saved_games.add(hades)
    url = reverse("games:my_games")

    html = unescape(client.get(url, {"q": "zzz", "on_sale": "1", "sort": "title"}).content.decode())

    # Nothing matches: a helpful empty state with a Clear filters link that keeps the sort.
    assert "No games match these filters." in html
    assert "Your wishlist is empty." not in html
    assert f'href="{url}?tab=wishlist&sort=title">Clear filters</a>' in html
    # The form keeps the search, filter and sort; the collection button adds to them.
    assert 'name="q" value="zzz"' in html
    assert 'name="on_sale" value="1" class="checkbox checkbox-sm" checked' in html
    assert '<option value="title" selected>' in html
    collection_link = re.search(rf'href="{url}\?([^"]*collection={coop.pk}[^"]*)"', html)[1]
    assert QueryDict(collection_link) == QueryDict(
        f"tab=wishlist&q=zzz&on_sale=1&sort=title&collection={coop.pk}"
    )

    filtered = unescape(client.get(f"{url}?{collection_link}&q=").content.decode())
    assert filtered.count('data-testid="saved-game-card"') == 1
    assert "Hades" in filtered
    assert f'<input type="hidden" name="collection" value="{coop.pk}">' in filtered


def test_my_games_lists_filters_and_sorts_with_every_provider_down(client, user, fake_http):
    # conftest's fake_http fails every request no test registered, as if all providers were down.
    client.force_login(user)
    save(user, "Hades", price="4.99", retail="19.99", low="4.99", priority=3)
    save(user, "Celeste", price="19.99", retail="19.99", notes="wait for a sale")
    url = reverse("games:my_games")

    for params in ({}, {"q": "sale"}, {"on_sale": "1", "near_low": "1"}, {"sort": "price"}):
        response = client.get(url, params)
        assert response.status_code == 200
        assert 'data-testid="saved-game-card"' in response.content.decode()
    assert len(fake_http.calls) == 0


@pytest.mark.parametrize(
    "params", [{"collection": "²"}, {"priority": "²"}, {"priority": "9" * 5000}, {"page": "²"}]
)
def test_unusual_digits_in_the_url_are_ignored(client, user, params):
    client.force_login(user)
    save(user, "Hades", price="4.99", retail="19.99")

    response = client.get(reverse("games:my_games"), params)

    assert response.status_code == 200
    assert "Hades" in response.content.decode()
