"""Forms used by restaurant owners to manage their business."""
from django import forms
from django.forms import modelformset_factory

from accounts.models import phone_validator
from core.forms_utils import StyledCheckboxSelectMultiple, checkbox_inputs, style_form

from .models import BusinessHours, DiningTable, MenuCategory, MenuItem, Restaurant, TableBlock


class RestaurantForm(forms.ModelForm):
    facilities = forms.MultipleChoiceField(
        choices=Restaurant.FACILITY_CHOICES, widget=StyledCheckboxSelectMultiple, required=False
    )
    phone = forms.CharField(max_length=20, validators=[phone_validator])

    class Meta:
        model = Restaurant
        fields = [
            "name", "restaurant_type", "description", "address", "area", "city", "state",
            "pincode", "latitude", "longitude", "phone", "email", "cuisines", "facilities",
            "avg_cost_for_two", "cover_image", "slot_interval_minutes",
            "booking_duration_minutes", "advance_booking_days",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "Tell customers about the food, ambience and specialities."}),
            "cuisines": StyledCheckboxSelectMultiple,
            "cover_image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "latitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "Optional, e.g. 28.6139"}),
            "longitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "Optional, e.g. 77.2090"}),
            "avg_cost_for_two": forms.NumberInput(attrs={"step": "1", "min": "0"}),
            "slot_interval_minutes": forms.NumberInput(attrs={"min": "15", "max": "240", "step": "15"}),
            "booking_duration_minutes": forms.NumberInput(attrs={"min": "30", "max": "360", "step": "15"}),
            "advance_booking_days": forms.NumberInput(attrs={"min": "1", "max": "180"}),
        }
        labels = {
            "avg_cost_for_two": "Average cost for two (₹)",
            "cover_image": "Cover image",
            "cuisines": "Cuisines served",
            "facilities": "Facilities",
        }
        help_texts = {
            "slot_interval_minutes": "Gap between bookable time slots, in minutes (for example 60 or 30).",
            "booking_duration_minutes": "How long each table booking lasts, in minutes.",
            "advance_booking_days": "How many days in advance customers can book.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)
        self.fields["city"].widget.attrs.update({
            "list": "city-suggestions", "placeholder": "Start typing, e.g. Vijayawada",
            "autocomplete": "address-level2",
        })
        self.fields["area"].widget.attrs.update({"placeholder": "e.g. Benz Circle"})
        self.fields["state"].widget.attrs.update({"placeholder": "e.g. Andhra Pradesh", "autocomplete": "address-level1"})
        if self.instance.pk:
            self.fields["facilities"].initial = self.instance.facilities or []


class MenuCategoryForm(forms.ModelForm):
    class Meta:
        model = MenuCategory
        fields = ["name", "description", "display_order"]
        widgets = {"display_order": forms.NumberInput(attrs={"min": "0"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)


class MenuItemForm(forms.ModelForm):
    class Meta:
        model = MenuItem
        fields = ["category", "name", "description", "price", "image", "is_veg", "is_available"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "price": forms.NumberInput(attrs={"step": "1", "min": "0"}),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }
        labels = {"is_veg": "Vegetarian", "image": "Item photo (optional)"}

    def __init__(self, *args, restaurant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = MenuCategory.objects.filter(restaurant=restaurant)
        style_form(self)
        checkbox_inputs(self, "is_veg", "is_available")

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("Price must be greater than zero.")
        return price


class DiningTableForm(forms.ModelForm):
    class Meta:
        model = DiningTable
        fields = ["name", "capacity", "location", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. T1 or Window Table"}),
            "capacity": forms.NumberInput(attrs={"min": "1", "max": "50"}),
        }

    def __init__(self, *args, restaurant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        style_form(self)
        checkbox_inputs(self, "is_active")

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if self.restaurant is not None:
            duplicates = self.restaurant.tables.filter(name__iexact=name)
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise forms.ValidationError("A table with this name already exists in this restaurant.")
        return name


class TableBlockForm(forms.ModelForm):
    class Meta:
        model = TableBlock
        fields = ["table", "date", "start_time", "end_time", "reason"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "reason": forms.TextInput(attrs={"placeholder": "e.g. Maintenance, private party"}),
        }
        labels = {
            "table": "Table (leave empty for the whole restaurant)",
            "start_time": "From (optional)",
            "end_time": "To (optional)",
        }

    def __init__(self, *args, restaurant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.restaurant = restaurant
        if restaurant is not None:
            self.instance.restaurant = restaurant
            self.fields["table"].queryset = restaurant.tables.all()
            self.fields["table"].empty_label = "Whole restaurant (all tables)"
        style_form(self)
        self.fields["table"].widget.attrs["class"] = "form-select"
        self.fields["start_time"].widget.attrs["class"] = "form-control"
        self.fields["end_time"].widget.attrs["class"] = "form-control"

    def save(self, commit=True):
        block = super().save(commit=False)
        block.restaurant = self.restaurant
        if commit:
            block.save()
        return block


class BusinessHoursForm(forms.ModelForm):
    class Meta:
        model = BusinessHours
        fields = ["open_time", "close_time", "is_closed"]
        widgets = {
            "open_time": forms.TimeInput(attrs={"type": "time"}),
            "close_time": forms.TimeInput(attrs={"type": "time"}),
        }
        labels = {"open_time": "Opens", "close_time": "Closes", "is_closed": "Closed all day"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)
        checkbox_inputs(self, "is_closed")


BusinessHoursFormSet = modelformset_factory(
    BusinessHours, form=BusinessHoursForm, extra=0, can_delete=False
)
