"""Tests for Toggl CSV parsing."""

import tempfile
from datetime import timedelta, timezone
from pathlib import Path

import pytest

from aw_import_toggl.__main__ import parse_toggl_csv, parse_duration


# --- parse_duration ---

def test_parse_duration_hms():
    assert parse_duration("01:30:00") == timedelta(hours=1, minutes=30)

def test_parse_duration_zero():
    assert parse_duration("00:00:00") == timedelta(0)

def test_parse_duration_ms():
    assert parse_duration("05:00") == timedelta(minutes=5)

def test_parse_duration_invalid():
    with pytest.raises(ValueError):
        parse_duration("not-a-duration")


# --- parse_toggl_csv ---

SAMPLE_CSV = """User,Email,Client,Project,Task,Description,Billable,Start date,Start time,End date,End time,Duration,Tags,Amount (USD)
Jane Doe,jane@example.com,Acme Corp,Website Redesign,Frontend,Fix navigation bug,Yes,2024-03-15,09:00:00,2024-03-15,10:30:00,01:30:00,bug fix,15.00
Jane Doe,jane@example.com,,Personal,,"Daily standup",No,2024-03-15,11:00:00,2024-03-15,11:15:00,00:15:00,,0.00
Jane Doe,jane@example.com,Acme Corp,Website Redesign,,Code review,Yes,2024-03-15,14:00:00,2024-03-15,15:00:00,01:00:00,"review, teamwork",10.00
"""

SAMPLE_CSV_WITH_SUMMARY = SAMPLE_CSV + "\n,,,,,,,,,,,,\n"


def _write_csv(content: str) -> Path:
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8")
    f.write(content)
    f.close()
    return Path(f.name)


def test_parse_basic():
    path = _write_csv(SAMPLE_CSV)
    entries = parse_toggl_csv(path)
    assert len(entries) == 3


def test_parse_skips_summary_row():
    """Toggl CSV exports append a totals row at bottom — it should be skipped."""
    path = _write_csv(SAMPLE_CSV_WITH_SUMMARY)
    entries = parse_toggl_csv(path)
    assert len(entries) == 3  # Same as without summary


def test_parse_fields():
    path = _write_csv(SAMPLE_CSV)
    entries = parse_toggl_csv(path)
    first = entries[0]

    assert first["project"] == "Website Redesign"
    assert first["client"] == "Acme Corp"
    assert first["description"] == "Fix navigation bug"
    assert first["billable"] is True
    assert first["tags"] == ["bug fix"]
    assert first["duration"] == timedelta(hours=1, minutes=30)
    assert first["timestamp"].year == 2024
    assert first["timestamp"].tzinfo == timezone.utc


def test_parse_empty_fields():
    path = _write_csv(SAMPLE_CSV)
    entries = parse_toggl_csv(path)
    second = entries[1]  # Personal, no client

    assert second["client"] == ""
    assert second["project"] == "Personal"
    assert second["billable"] is False
    assert second["tags"] == []


def test_parse_multi_tag():
    path = _write_csv(SAMPLE_CSV)
    entries = parse_toggl_csv(path)
    third = entries[2]

    assert "review" in third["tags"]
    assert "teamwork" in third["tags"]


def test_parse_duration_values():
    path = _write_csv(SAMPLE_CSV)
    entries = parse_toggl_csv(path)
    durations = [e["duration"] for e in entries]
    total = sum(durations, timedelta())
    assert total == timedelta(hours=2, minutes=45)
