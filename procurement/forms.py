from django import forms

from accounts.forms import StyledFormMixin
from inventory.forms import date_input
from inventory.models import Location, Supply

from .models import ProcurementRequest


class RequestForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ProcurementRequest
        fields = ["supply", "quantity", "deliver_to", "emergency_event", "priority", "needed_by", "notes"]
        widgets = {"needed_by": date_input(), "notes": forms.Textarea(attrs={"rows": 3})}
        labels = {"emergency_event": "Emergency (optional)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from emergencies.models import EmergencyEvent

        self.fields["supply"].queryset = Supply.objects.filter(is_active=True)
        self.fields["deliver_to"].queryset = Location.objects.filter(is_active=True)
        self.fields["emergency_event"].queryset = EmergencyEvent.objects.exclude(status=EmergencyEvent.Status.CLOSED)
        self.fields["quantity"].min_value = 1
        self.fields["quantity"].widget.attrs["min"] = 1

    def clean(self):
        cleaned = super().clean()
        event, supply = cleaned.get("emergency_event"), cleaned.get("supply")
        if event and supply and ProcurementRequest.objects.filter(
            emergency_event=event, supply=supply,
            status__in=[ProcurementRequest.Status.OPEN, ProcurementRequest.Status.ORDERED],
        ).exists():
            raise forms.ValidationError("There is already an open request for this supply and emergency.")
        return cleaned


class OrderForm(StyledFormMixin, forms.Form):
    supplier = forms.CharField(max_length=120)
    expected_date = forms.DateField(required=False, widget=date_input(), label="Expected delivery")
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Note")


class ReceiveDeliveryForm(StyledFormMixin, forms.Form):
    quantity = forms.IntegerField(min_value=1, label="Quantity received")
    expiry_date = forms.DateField(required=False, widget=date_input(),
                                  help_text="Required for supplies that track expiry.")
    batch_number = forms.CharField(required=False, max_length=50)
