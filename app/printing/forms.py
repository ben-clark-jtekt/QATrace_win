"""Forms for QATrace label data entry."""

from django import forms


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
