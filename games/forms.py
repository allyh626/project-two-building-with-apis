from django import forms

from .models import SavedGame


class WishlistDetailsForm(forms.ModelForm):
    """The "Your details" form for a wishlist game: priority and notes."""

    class Meta:
        model = SavedGame
        fields = ["priority", "notes"]
        widgets = {"priority": forms.RadioSelect, "notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The model allows no priority (obtained games have none), but a wishlist game needs one.
        self.fields["priority"].required = True
        self.fields["priority"].choices = SavedGame.Priority.choices
