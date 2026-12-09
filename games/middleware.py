"""Middleware for GameWish pages."""

from django.shortcuts import render


class FriendlyMethodNotAllowedMiddleware:
    """Show a styled page instead of the blank one Django sends for a 405.

    Django's require_POST (and its POST-only logout view) answer a GET with an empty 405, which
    a browser shows as a white screen. Django has no template hook for 405 as it does for 404
    and 500, so this fills in the empty body. The status and Allow header are kept, and a 405
    that already has a body (such as a JSON API error) is left alone.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code != 405 or response.content:
            return response
        page = render(request, "405.html", status=405)
        if "Allow" in response:
            page["Allow"] = response["Allow"]
        return page
