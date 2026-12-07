import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse


@pytest.mark.django_db
def test_signup_creates_account_and_lands_on_my_games_logged_in(client):
    response = client.post(
        reverse("accounts:signup"),
        {
            "username": "newplayer",
            "password1": "a-Strong-pass-123",
            "password2": "a-Strong-pass-123",
        },
    )

    assert response.status_code == 302
    assert response.url == reverse("games:my_games")
    assert get_user_model().objects.filter(username="newplayer").exists()

    landing = client.get(response.url)
    assert landing.status_code == 200
    assert landing.wsgi_request.user.is_authenticated
    assert landing.wsgi_request.user.username == "newplayer"
