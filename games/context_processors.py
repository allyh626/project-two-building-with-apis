from .models import SavedGame


def wishlist_count(request):
    """The signed-in user's wishlist size, for the nav badge."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    count = SavedGame.objects.filter(user=user, state=SavedGame.State.WISHLIST).count()
    return {"wishlist_count": count}
