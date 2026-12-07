from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def my_games(request):
    return render(request, "games/my_games.html")


@login_required
def browse(request):
    return render(request, "games/browse.html")
