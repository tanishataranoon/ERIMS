from django import forms
from django.core.exceptions import ValidationError

from inventory.forms import BootstrapFormMixin, date_input
from inventory.models import Supply

from .models import EmergencyEvent, EventRequirement


class EventForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmergencyEvent
        fields = [
            "name",
            "event_type",
            "severity",
            "status",
            "response_location",
            "affected_area",
            "latitude",
            "longitude",
            "start_date",
            "end_date",
            "description",
        ]
        widgets = {
            "start_date": date_input(),
            "end_date": date_input(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "latitude": forms.NumberInput(attrs={"step": "0.00001"}),
            "longitude": forms.NumberInput(attrs={"step": "0.00001"}),
        }
        help_texts = {
            "latitude": "Click the map to fill in, or type it.",
            "affected_area": "Districts or upazilas affected.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from inventory.models import Location

        self.fields["response_location"].queryset = Location.objects.filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        lat, lng = cleaned.get("latitude"), cleaned.get("longitude")
        if (lat is None) != (lng is None):
            raise ValidationError("Give both latitude and longitude, or neither.")
        if lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValidationError("Those coordinates are outside the valid range.")
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date can't be before the start date.")
        return cleaned


class RequirementForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EventRequirement
        fields = ["supply", "quantity_required", "priority"]

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.fields["supply"].queryset = Supply.objects.filter(is_active=True)
        self.fields["quantity_required"].widget.attrs["min"] = 1

    def clean_quantity_required(self):
        value = self.cleaned_data["quantity_required"]
        if value < 1:
            raise ValidationError("Quantity must be at least 1.")
        return value

    def clean_supply(self):
        supply = self.cleaned_data["supply"]
        if EventRequirement.objects.filter(event=self.event, supply=supply).exists():
            raise ValidationError("This supply is already listed for this emergency.")
        return supply
