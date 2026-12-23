"""Tests for guided label data-entry form validation."""

from printing.forms import LabelDataEntryForm

VALID_FORM_DATA = {
    "serial_number": "00123-ABC 45",
    "line": "JF1",
    "shift": "1st",
    "operator_name": "operator1",
}


def test_form_contains_required_fields_and_approved_choices() -> None:
    form = LabelDataEntryForm()

    assert set(form.fields) == {"serial_number", "line", "shift", "operator_name"}
    assert [choice[0] for choice in form.fields["line"].choices] == [
        "JF1",
        "JF2",
        "JP1",
        "JP2",
        "MidshaftA",
        "MidshaftB",
    ]
    assert [choice[0] for choice in form.fields["shift"].choices] == ["1st", "2nd", "3rd"]
    assert [choice[0] for choice in form.fields["operator_name"].choices] == [
        "operator1",
        "operator2",
        "operator3",
    ]


def test_valid_form_preserves_serial_number_as_string() -> None:
    data = {**VALID_FORM_DATA, "serial_number": " 000123-ABC  "}
    form = LabelDataEntryForm(data)

    assert form.is_valid()
    assert form.cleaned_data["serial_number"] == " 000123-ABC  "
    assert isinstance(form.cleaned_data["serial_number"], str)


def test_missing_required_fields_are_rejected() -> None:
    form = LabelDataEntryForm({})

    assert not form.is_valid()
    assert set(form.errors) == {"serial_number", "line", "shift", "operator_name"}


def test_unapproved_dropdown_values_are_rejected() -> None:
    data = {
        **VALID_FORM_DATA,
        "line": "OTHER",
        "shift": "4th",
        "operator_name": "operator4",
    }
    form = LabelDataEntryForm(data)

    assert not form.is_valid()
    assert set(form.errors) == {"line", "shift", "operator_name"}


def test_browser_supplied_timestamp_is_not_a_form_field() -> None:
    data = {**VALID_FORM_DATA, "timestamp": "1"}
    form = LabelDataEntryForm(data)

    assert form.is_valid()
    assert "timestamp" not in form.cleaned_data
