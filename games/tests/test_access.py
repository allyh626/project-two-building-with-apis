import pytest
from django.urls import reverse


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/", "/my-games/", "/browse/"])
def test_anonymous_visitor_is_redirected_to_login(client, path):
    response = client.get(path, follow=True)

    assert response.redirect_chain, f"{path} served a page instead of redirecting"
    final_url, status = response.redirect_chain[-1]
    assert status == 302
    assert final_url.startswith(reverse("login"))
    assert response.templates[0].name == "registration/login.html"
