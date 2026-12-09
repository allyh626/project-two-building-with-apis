from decimal import Decimal

from django import forms

from .models import Collection, SavedGame

# Highest first, as the rating select lists them.
RATING_CHOICES = [("", "Not rated")] + [
    (f"{half / 2:.1f}", f"{half / 2:.1f}") for half in range(10, 0, -1)
]


class CollectionsFieldMixin(forms.Form):
    """A checkbox per collection for the "Your details" form. The links live on Collection, so
    the ModelForm doesn't save them itself: save() sets them after the game is saved."""

    collections = forms.ModelMultipleChoiceField(
        queryset=Collection.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the game's owner's collections can be offered or chosen: another user's
        # collection ID fails validation like any unknown choice.
        self.fields["collections"].queryset = Collection.objects.filter(user=self.instance.user)
        if self.instance.pk:
            self.initial["collections"] = list(self.instance.collections.all())

    def save(self, commit=True):
        saved = super().save(commit=commit)
        if commit:
            saved.collections.set(self.cleaned_data["collections"])
        return saved


class WishlistDetailsForm(CollectionsFieldMixin, forms.ModelForm):
    """The "Your details" form for a wishlist game: priority and notes."""

    class Meta:
        model = SavedGame
        fields = ["priority", "collections", "notes"]
        widgets = {"priority": forms.RadioSelect, "notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The model allows no priority (obtained games have none), but a wishlist game needs one.
        self.fields["priority"].required = True
        self.fields["priority"].choices = SavedGame.Priority.choices


class ObtainedDetailsForm(CollectionsFieldMixin, forms.ModelForm):
    """The "Your details" form for an obtained game: rating, completion status and notes."""

    rating = forms.TypedChoiceField(
        choices=RATING_CHOICES, coerce=Decimal, empty_value=None, required=False
    )

    class Meta:
        model = SavedGame
        fields = ["rating", "completion_status", "collections", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # An obtained game always has a status, so there is no blank choice.
        self.fields["completion_status"].required = True
        self.fields["completion_status"].choices = SavedGame.CompletionStatus.choices
        if self.instance.rating is not None:
            self.initial["rating"] = f"{self.instance.rating:.1f}"


DUPLICATE_COLLECTION_NAME = "You already have a collection with that name."


class CollectionForm(forms.ModelForm):
    """Create or rename one of the user's collections."""

    class Meta:
        model = Collection
        fields = ["name"]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["name"].help_text = "For example “Co-op with friends” or “Under $10”."

    def clean_name(self):
        # The form has no user field, so Django skips the per-user unique constraint: check it
        # here, ignoring case as the constraint does.
        name = self.cleaned_data["name"]
        taken = Collection.objects.filter(user=self.user, name__iexact=name)
        if self.instance.pk:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError(DUPLICATE_COLLECTION_NAME, code="duplicate_name")
        return name
