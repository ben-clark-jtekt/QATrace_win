"""Forms for QATrace label data entry."""

from django import forms

from .models import Label, Printer, PrintJob

MAX_PRINT_COPIES = 10


class LabelDataEntryForm(forms.Form):
    LINE_CHOICES = (
        ("JF1", "JF1"),
        ("JF2", "JF2"),
        ("JP1", "JP1"),
        ("JP2", "JP2"),
        ("MidshaftA", "MidshaftA"),
        ("MidshaftB", "MidshaftB"),
    )
    SHIFT_CHOICES = (
        ("1st", "1st"),
        ("2nd", "2nd"),
        ("3rd", "3rd"),
    )
    OPERATOR_CHOICES = (
        ("operator1", "operator1"),
        ("operator2", "operator2"),
        ("operator3", "operator3"),
    )

    serial_number = forms.CharField(
        label="Serial Number",
        max_length=64,
        strip=False,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "off",
                "autofocus": True,
                "inputmode": "text",
            }
        ),
    )
    line = forms.ChoiceField(label="Line", choices=LINE_CHOICES)
    shift = forms.ChoiceField(label="Shift", choices=SHIFT_CHOICES)
    operator_name = forms.ChoiceField(label="Operator Name", choices=OPERATOR_CHOICES)


class LabelSearchForm(forms.Form):
    serial_number = forms.CharField(
        label="Serial Number Search",
        required=False,
        strip=False,
        max_length=64,
    )


class LabelModelChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj: Label) -> str:
        return f"#{obj.pk} — {obj.serial_number}"


class PrintJobRequestForm(forms.Form):
    label = LabelModelChoiceField(
        label="Label",
        queryset=Label.objects.none(),
        empty_label=None,
    )
    printer = forms.ModelChoiceField(
        label="Printer",
        queryset=Printer.objects.none(),
        empty_label=None,
    )
    copies = forms.IntegerField(
        label="Copies",
        min_value=1,
        max_value=MAX_PRINT_COPIES,
        initial=1,
        help_text=f"Maximum {MAX_PRINT_COPIES} copies per request.",
    )
    submission_token = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, label_queryset=None, **kwargs):
        super().__init__(*args, **kwargs)
        if label_queryset is None:
            label_queryset = Label.objects.order_by("serial_number", "id")
        self.fields["label"].queryset = label_queryset
        self.fields["printer"].queryset = Printer.objects.filter(is_active=True).order_by("name")


class PrintJobFilterForm(forms.Form):
    status = forms.ChoiceField(
        required=False,
        choices=(("", "All statuses"), *PrintJob.Status.choices),
    )
    printer = forms.ModelChoiceField(
        required=False,
        queryset=Printer.objects.order_by("name"),
        empty_label="All printers",
    )
    serial_number = forms.CharField(required=False, strip=False, max_length=64)
    requested_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
