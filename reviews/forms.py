"""Review and complaint forms."""
from django import forms

from bookings.models import Booking
from core.forms_utils import StyledRadioSelect, style_form
from restaurants.models import Restaurant

from .models import Complaint, Review


class ReviewForm(forms.ModelForm):
    RATING_CHOICES = [
        (5, "5 - Excellent"),
        (4, "4 - Very good"),
        (3, "3 - Average"),
        (2, "2 - Poor"),
        (1, "1 - Terrible"),
    ]
    rating = forms.ChoiceField(choices=RATING_CHOICES, widget=StyledRadioSelect)

    class Meta:
        model = Review
        fields = ["rating", "comment"]
        widgets = {
            "comment": forms.Textarea(
                attrs={"rows": 4, "placeholder": "What did you like? What could be better?"}
            )
        }
        labels = {"rating": "Your rating", "comment": "Your review (optional)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)

    def clean_comment(self):
        comment = (self.cleaned_data.get("comment") or "").strip()
        if len(comment) > 1000:
            raise forms.ValidationError("Keep your review under 1000 characters.")
        return comment


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["restaurant", "booking", "subject", "message"]
        widgets = {
            "subject": forms.TextInput(attrs={"placeholder": "Short summary of the problem"}),
            "message": forms.Textarea(attrs={"rows": 5, "placeholder": "Tell us what happened. Include dates and booking IDs if possible."}),
        }
        labels = {
            "restaurant": "Related restaurant (optional)",
            "booking": "Related booking (optional)",
            "subject": "Subject",
            "message": "Details",
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["restaurant"].queryset = Restaurant.objects.filter(status=Restaurant.Status.APPROVED).order_by("name")
        self.fields["restaurant"].required = False
        bookings = Booking.objects.none()
        if user is not None and user.is_authenticated:
            bookings = Booking.objects.filter(customer=user).select_related("restaurant").order_by("-date")
        self.fields["booking"].queryset = bookings
        self.fields["booking"].required = False
        self.fields["booking"].label_from_instance = (
            lambda b: f"{b.booking_id} - {b.restaurant.name} ({b.date:%d %b %Y})"
        )
        style_form(self)

    def clean(self):
        data = super().clean()
        booking = data.get("booking")
        if booking and self.user is not None and booking.customer_id != self.user.pk:
            raise forms.ValidationError("You can link only your own bookings.")
        return data
