import pytest
from django.urls import reverse


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/my-games/",
        "/my-games/1/",
        "/my-games/1/delete/",
        "/my-games/1/obtain/",
        "/my-games/1/unobtain/",
        "/my-games/refresh/",
        "/my-games/1/refresh/",
        "/collections/new/",
        "/collections/1/edit/",
        "/collections/1/delete/",
        "/browse/",
    ],
)
def test_anonymous_visitor_is_redirected_to_login(client, path):
    response = client.get(path, follow=True)

    assert response.redirect_chain, f"{path} served a page instead of redirecting"
    final_url, status = response.redirect_chain[-1]
    assert status == 302
    assert final_url.startswith(reverse("login"))
    assert response.templates[0].name == "registration/login.html"


@pytest.mark.django_db
def test_anonymous_save_is_redirected_to_login_and_calls_no_provider(client, fake_http):
    response = client.post("/browse/save/", {"game_id": "82", "q": "portal"})

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))
    assert len(fake_http.calls) == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "/my-games/1/",
        "/my-games/1/delete/",
        "/my-games/1/obtain/",
        "/my-games/1/unobtain/",
        "/my-games/refresh/",
        "/my-games/1/refresh/",
        "/collections/new/",
        "/collections/1/edit/",
        "/collections/1/delete/",
    ],
)
def test_anonymous_post_is_redirected_to_login(client, path):
    response = client.post(path, {"priority": "3"})

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))
