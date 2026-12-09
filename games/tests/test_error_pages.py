import re

import pytest

from games import services


def test_unknown_page_shows_the_friendly_404_page(logged_in_client):
    response = logged_in_client.get("/no-such-page/")

    assert response.status_code == 404
    html = response.content.decode()
    assert "We couldn't find that page." in html
    assert '<link rel="stylesheet" href="/static/css/app.css">' in html
    assert not re.search(r'<(?:link|script)[^>]+(?:href|src)="(?:https?:)?//', html)


def test_unexpected_error_shows_the_friendly_500_page_without_a_stack_trace(
    logged_in_client, monkeypatch
):
    def broken_search(title):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(services, "search_games", broken_search)
    logged_in_client.raise_request_exception = False

    response = logged_in_client.get("/browse/", {"q": "portal"})

    assert response.status_code == 500
    html = response.content.decode()
    assert "Something went wrong on our end." in html
    assert "your saved games are safe" in html
    assert "secret internal detail" not in html
    assert "Traceback" not in html
    assert '<link rel="stylesheet" href="/static/css/app.css">' in html
    assert not re.search(r'<(?:link|script)[^>]+(?:href|src)="(?:https?:)?//', html)


@pytest.mark.parametrize(
    "path", ["/my-games/refresh/", "/my-games/1/refresh/", "/browse/save/", "/accounts/logout/"]
)
def test_opening_a_button_only_address_shows_the_friendly_405_page(logged_in_client, path):
    response = logged_in_client.get(path)

    assert response.status_code == 405
    assert "POST" in response["Allow"]
    html = response.content.decode()
    assert "That address only works from a button." in html
    assert "Go to My games" in html
    assert '<link rel="stylesheet" href="/static/css/app.css">' in html
