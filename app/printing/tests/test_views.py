"""Tests for the guided label data-entry workflow."""

import re
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from printing.models import Label
from printing.views import format_label_timestamp

LABEL_ENTRY_URL = reverse("printing:label_entry")
VALID_POST = {
    "serial_number": "00123-ABC 45",
    "line": "JF1",
    "shift": "1st",
    "operator_name": "operator1",
}


def test_label_entry_page_loads_with_guided_fields(client: Client) -> None:
    response = client.get(LABEL_ENTRY_URL)

    assert response.status_code == 200
    content = response.content.decode()
    assert 'name="serial_number"' in content
    assert 'name="line"' in content
    assert 'name="shift"' in content
    assert 'name="operator_name"' in content
    assert re.search(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}", content)


@pytest.mark.django_db
def test_valid_submission_creates_label_with_fixed_metadata(client: Client) -> None:
    with patch("printing.views._current_unix_timestamp", return_value=1784116800):
        response = client.post(LABEL_ENTRY_URL, data=VALID_POST)

    label = Label.objects.get()
    assert label.serial_number == "00123-ABC 45"
    assert label.metadata == {
        "line": "JF1",
        "shift": "1st",
        "operator_name": "operator1",
        "timestamp": 1784116800,
    }
    assert label.metadata_version == 1
    assert label.created_by is None
    assert response.status_code == 302
    assert response.url == reverse("printing:label_created", args=[label.pk])


@pytest.mark.django_db
def test_serial_number_formatting_is_persisted_unchanged(client: Client) -> None:
    serial_number = " 000123-ABC  "
    response = client.post(LABEL_ENTRY_URL, data={**VALID_POST, "serial_number": serial_number})

    assert response.status_code == 302
    assert Label.objects.get().serial_number == serial_number


@pytest.mark.django_db
def test_browser_timestamp_cannot_override_server_timestamp(client: Client) -> None:
    with patch("printing.views._current_unix_timestamp", return_value=1784116800):
        response = client.post(LABEL_ENTRY_URL, data={**VALID_POST, "timestamp": "1"})

    assert response.status_code == 302
    assert Label.objects.get().metadata["timestamp"] == 1784116800


@pytest.mark.django_db
def test_authenticated_user_is_recorded_as_label_creator(client: Client) -> None:
    user = get_user_model().objects.create_user(username="qa-operator")
    client.force_login(user)

    response = client.post(LABEL_ENTRY_URL, data=VALID_POST)

    assert response.status_code == 302
    assert Label.objects.get().created_by == user


@pytest.mark.django_db
def test_invalid_dropdown_values_show_validation_errors(client: Client) -> None:
    response = client.post(
        LABEL_ENTRY_URL,
        data={
            **VALID_POST,
            "line": "OTHER",
            "shift": "4th",
            "operator_name": "operator4",
        },
    )

    assert response.status_code == 200
    assert not Label.objects.exists()
    assert "line" in response.context["form"].errors
    assert "shift" in response.context["form"].errors
    assert "operator_name" in response.context["form"].errors


@pytest.mark.django_db
def test_duplicate_serial_requires_session_backed_confirmation(client: Client) -> None:
    original = Label.objects.create(serial_number=VALID_POST["serial_number"])

    response = client.post(LABEL_ENTRY_URL, data=VALID_POST)

    assert response.status_code == 200
    assert Label.objects.count() == 1
    assert b"already exists" in response.content
    assert VALID_POST["serial_number"].encode() in response.content
    assert "printing.pending_duplicate_label" in client.session
    assert Label.objects.get() == original


@pytest.mark.django_db
def test_crafted_duplicate_confirmation_cannot_create_label(client: Client) -> None:
    Label.objects.create(serial_number=VALID_POST["serial_number"])

    response = client.post(
        LABEL_ENTRY_URL,
        data={**VALID_POST, "duplicate_action": "confirm"},
    )

    assert response.status_code == 200
    assert Label.objects.count() == 1
    assert b"confirmation expired" in response.content


@pytest.mark.django_db
def test_cancelled_duplicate_creates_no_label_and_preserves_values(client: Client) -> None:
    Label.objects.create(serial_number=VALID_POST["serial_number"])
    client.post(LABEL_ENTRY_URL, data=VALID_POST)

    response = client.post(LABEL_ENTRY_URL, data={"duplicate_action": "cancel"})

    assert response.status_code == 200
    assert Label.objects.count() == 1
    assert b"no label was created" in response.content
    assert VALID_POST["serial_number"].encode() in response.content
    assert "printing.pending_duplicate_label" not in client.session


@pytest.mark.django_db
def test_confirmed_duplicate_creates_separate_unchanged_label(client: Client) -> None:
    original = Label.objects.create(
        serial_number=VALID_POST["serial_number"],
        metadata={"existing": True},
    )
    client.post(LABEL_ENTRY_URL, data=VALID_POST)

    with patch("printing.views._current_unix_timestamp", return_value=1784116800):
        response = client.post(
            LABEL_ENTRY_URL,
            data={"duplicate_action": "confirm", "serial_number": "tampered"},
        )

    assert response.status_code == 302
    labels = list(Label.objects.order_by("id"))
    assert len(labels) == 2
    original.refresh_from_db()
    assert original.metadata == {"existing": True}
    assert labels[1].serial_number == VALID_POST["serial_number"]
    assert labels[1].metadata["timestamp"] == 1784116800


@pytest.mark.django_db
def test_created_page_displays_serial_metadata_and_another_entry_link(client: Client) -> None:
    with patch("printing.views._current_unix_timestamp", return_value=1784116800):
        response = client.post(LABEL_ENTRY_URL, data=VALID_POST, follow=True)

    assert response.status_code == 200
    content = response.content.decode()
    assert "Label saved successfully" in content
    assert VALID_POST["serial_number"] in content
    assert "07/15/2026 08:00:00" in content
    assert "JF1" in content
    assert "1st" in content
    assert "operator1" in content
    assert 'href="/labels/new/"' in content


def test_eastern_timestamp_display_handles_standard_and_daylight_time() -> None:
    # 2026-01-15 12:00 UTC is EST (UTC-5); 2026-07-15 12:00 UTC is EDT (UTC-4).
    assert format_label_timestamp(1768478400) == "01/15/2026 07:00:00"
    assert format_label_timestamp(1784116800) == "07/15/2026 08:00:00"
