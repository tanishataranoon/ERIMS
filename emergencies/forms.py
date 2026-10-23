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
            "start_date",
            "end_date",
            "description",
        ]
        widgets = {
            "start_date": date_input(),
            "end_date": date_input(),
            "description": forms.Textarea(attrs={"rows": 3}),
        }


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
