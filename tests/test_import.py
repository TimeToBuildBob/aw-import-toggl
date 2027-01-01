"""The sample has the header, byte order mark and formats of real exports."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from typer.testing import CliRunner

from aw_import_toggl import __main__ as toggl

HEADER = (
    "User,Email,Client,Project,Task,Description,Billable,Start date,Start time,"
    "End date,End time,Duration,Tags,Amount (USD)\n"
)
JANE = (
    "Jane,j@example.com,Acme,Website,,Fix navigation,Yes,2024-03-15,09:00:00,2024-03-15,10:30:00,01:30:00,\"bug, web\",15.00\n"
    "Jane,j@example.com,,,,,No,2024-07-15,23:30:00,2024-07-16,00:30:00,01:00:00,,\n"
    "Jane,j@example.com,,Website,,started by mistake,No,2024-07-16,08:00:00,2024-07-16,08:00:00,00:00:00,,\n"
)
JOHN = "John,x@example.com,,Website,,Review,No,2024-03-15,11:00:00,2024-03-15,12:00:00,01:00:00,,\n"
NEW_YORK = ZoneInfo("America/New_York")


@pytest.fixture
def export(tmp_path):
    def write(text):
        path = tmp_path / "toggl.csv"
        path.write_text(text, encoding="utf-8-sig")
        return path

    return write


def test_times_are_local_in_summer_and_winter(export):
    march, july = toggl.parse_toggl_csv(export(HEADER + JANE), ZoneInfo("Europe/Stockholm"))
    assert march["start"] == datetime(2024, 3, 15, 8, 0, tzinfo=timezone.utc)
    assert july["start"] == datetime(2024, 7, 15, 21, 30, tzinfo=timezone.utc)


def test_default_zone_is_the_computers(export, monkeypatch):
    time = pytest.importorskip("time")
    if not hasattr(time, "tzset"):
        pytest.skip("no tzset on Windows")
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        entries = toggl.parse_toggl_csv(export(HEADER + JANE))
    finally:
        monkeypatch.undo()
        time.tzset()
    assert entries[0]["start"] == datetime(2024, 3, 15, 13, 0, tzinfo=timezone.utc)


def test_fields(export):
    first, second = toggl.parse_toggl_csv(export(HEADER + JANE), NEW_YORK)  # not the empty entry
    assert first["duration"] == timedelta(hours=1, minutes=30)
    assert first["data"] == {
        "app": "Website",
        "title": "Fix navigation",
        "client": "Acme",
        "task": "",
        "tags": "bug, web",
        "billable": True,
    }
    assert second["data"]["app"] == "(no project)"
    assert second["data"]["title"] == "(no description)"


def test_empty_lines_are_skipped(export):
    entries = toggl.parse_toggl_csv(export(HEADER + JANE + ",,,,,,,,,,,,,\n\n"), NEW_YORK)
    assert len(entries) == 2


def test_one_person_only(export):
    entries = toggl.parse_toggl_csv(export(HEADER + JANE + JOHN), NEW_YORK)
    with pytest.raises(toggl.ExportError, match="Jane, John"):
        toggl._only_user(entries, None)
    assert [e["user"] for e in toggl._only_user(entries, "John")] == ["John"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("Project,Duration\nWebsite,01:00:00\n", "no column Start date and no column Start time"),
        ("", "no column"),
        (HEADER + JANE.replace("2024-07-15", "7/15/2024"), "Line 3.*Nothing was imported"),
        (HEADER + JANE.replace("01:30:00,", "1.5,"), "Line 2.*1.5"),
        (HEADER + JANE + ",,,,,,,,,,,,,\n" + JOHN.replace("2024-03-15,11", ",11", 1), "Line 6.*no start date.*Nothing was imported"),
    ],
)
def test_other_files_are_refused(export, text, message):
    with pytest.raises(toggl.ExportError, match=message):
        toggl.parse_toggl_csv(export(text), NEW_YORK)


class FakeServer:
    """Keeps buckets as ActivityWatch does, as far as the importer uses them."""

    Response = toggl.requests.Response
    ConnectionError = toggl.requests.ConnectionError
    RequestException = toggl.requests.RequestException

    def __init__(self):
        self.buckets = {}
        self.ids = 0

    def _reply(self, body=None, status=200):
        resp = self.Response()
        resp.status_code = status
        resp.json = lambda: body
        return resp

    def post(self, url, json, timeout):
        name = url.split("/buckets/")[1].split("/")[0]
        if not url.endswith("/events"):
            known = name in self.buckets
            self.buckets.setdefault(name, [])
            return self._reply(status=304 if known else 200)
        for event in json:
            self.ids += 1
            self.buckets[name].append({**event, "id": self.ids})
        return self._reply()

    def get(self, url, params, timeout):
        return self._reply(list(self.buckets[url.split("/buckets/")[1].split("/")[0]]))

    def delete(self, url, timeout):
        name, _, id = url.split("/buckets/")[1].split("/")
        self.buckets[name] = [e for e in self.buckets[name] if e["id"] != int(id)]
        return self._reply()


def test_importing_again_adds_only_what_is_new(export, monkeypatch):
    server = FakeServer()
    monkeypatch.setattr(toggl, "requests", server)
    # Overlaps Jane's first entry by half an hour; the time away must count it once.
    later = "Jane,j@example.com,,Mail,,,No,2024-03-15,10:00:00,2024-03-15,11:00:00,01:00:00,,\n"
    for text, new in ((JANE, 2), (JANE, 0), (JANE + later, 1)):
        args = ["import", str(export(HEADER + text)), "--timezone", "America/New_York"]
        result = CliRunner().invoke(toggl.app, args)
        assert result.exit_code == 0, result.output
        assert f"{new} of them new" in result.output
    assert len(server.buckets[toggl.ENTRIES[0]]) == 3
    active = sorted(server.buckets[toggl.ACTIVE[0]], key=lambda e: e["timestamp"])
    assert [e["duration"] for e in active] == [7200, 3600]
