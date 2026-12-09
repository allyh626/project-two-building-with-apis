from decimal import Decimal

from django import forms

from .models import SavedGame

# Highest first, as the rating select lists them.
RATING_CHOICES = [("", "Not rated")] + [
    (f"{half / 2:.1f}", f"{half / 2:.1f}") for half in range(10, 0, -1)
]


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


class ObtainedDetailsForm(forms.ModelForm):
    """The "Your details" form for an obtained game: rating, completion status and notes."""

    rating = forms.TypedChoiceField(
        choices=RATING_CHOICES, coerce=Decimal, empty_value=None, required=False
    )

    class Meta:
        model = SavedGame
        fields = ["rating", "completion_status", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # An obtained game always has a status, so there is no blank choice.
        self.fields["completion_status"].required = True
        self.fields["completion_status"].choices = SavedGame.CompletionStatus.choices
        if self.instance.rating is not None:
            self.initial["rating"] = f"{self.instance.rating:.1f}"
