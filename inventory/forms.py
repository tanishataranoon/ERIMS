from django import forms

from emergencies.models import EmergencyEvent

from .models import Location, StockBatch, StockTransaction, Supply


class BootstrapFormMixin:
    """Adds Bootstrap classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = f"{field.widget.attrs.get('class', '')} {css}".strip()


def date_input():
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


def supplies():
    return Supply.objects.filter(is_active=True)


def locations():
    return Location.objects.filter(is_active=True)


def open_events():
    return EmergencyEvent.objects.exclude(status=EmergencyEvent.Status.CLOSED)


class ReceiveForm(BootstrapFormMixin, forms.Form):
    supply = forms.ModelChoiceField(queryset=supplies())
    location = forms.ModelChoiceField(queryset=locations())
    quantity = forms.IntegerField(min_value=1)
    expiry_date = forms.DateField(
        required=False, widget=date_input(), help_text="Required for supplies that track expiry."
    )
    batch_number = forms.CharField(required=False, max_length=50)
    reference = forms.CharField(required=False, max_length=100, label="Reference (challan / PO)")
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Note")


class DispatchForm(BootstrapFormMixin, forms.Form):
    supply = forms.ModelChoiceField(queryset=supplies())
    location = forms.ModelChoiceField(queryset=locations(), label="Dispatch from")
    quantity = forms.IntegerField(min_value=1)
    emergency_event = forms.ModelChoiceField(queryset=open_events(), required=False, label="Emergency (optional)")
    reference = forms.CharField(required=False, max_length=100)
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Note")


class TransferForm(BootstrapFormMixin, forms.Form):
    supply = forms.ModelChoiceField(queryset=supplies())
    from_location = forms.ModelChoiceField(queryset=locations())
    to_location = forms.ModelChoiceField(queryset=locations())
    quantity = forms.IntegerField(min_value=1)
    emergency_event = forms.ModelChoiceField(queryset=open_events(), required=False, label="Emergency (optional)")
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Note")


class AdjustForm(BootstrapFormMixin, forms.Form):
    batch = forms.ModelChoiceField(queryset=StockBatch.objects.in_stock().select_related("supply", "location"))
    new_quantity = forms.IntegerField(min_value=0, label="Counted quantity")
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), label="Reason (required)")


class WriteOffForm(BootstrapFormMixin, forms.Form):
    WRITE_OFF_TYPES = [
        (StockTransaction.Type.DAMAGED, "Damaged"),
        (StockTransaction.Type.EXPIRED, "Expired"),
    ]
    batch = forms.ModelChoiceField(queryset=StockBatch.objects.in_stock().select_related("supply", "location"))
    quantity = forms.IntegerField(min_value=1)
    transaction_type = forms.ChoiceField(choices=WRITE_OFF_TYPES, label="Reason type")
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Note")
