"""Import Toggl Track time entries into ActivityWatch.

Reads the CSV file of Toggl Track's Detailed report. Its dates and times are
local times, without a time zone:

  User, Email, Client, Project, Task, Description, Billable,
  Start date, Start time, End date, End time, Duration, Tags, Amount (USD)
"""

import csv
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import requests
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

app = typer.Typer(
    help="Import Toggl Track time entries into ActivityWatch.",
    no_args_is_help=True,
)
console = Console()

AW_API = "http://localhost:5600/api"
# A device of its own, so that the history never hides what ActivityWatch records.
HOST = "toggl"
# The Activity page shows a device only if it has a bucket of both types.
ENTRIES = (f"aw-import-toggl-window_{HOST}", "currentwindow")
ACTIVE = (f"aw-import-toggl-afk_{HOST}", "afkstatus")
NEEDED = ("Start date", "Start time", "Duration")
CHUNK = 5000


class ExportError(Exception):
    """The file is not one we can import. The message says what to do."""


def parse_duration(text: str) -> timedelta:
    """Parse Toggl's duration, such as 01:30:00."""
    match = re.fullmatch(r"(\d+):([0-5]?\d):([0-5]?\d)", text.strip())
    if not match:
        raise ValueError(f"{text!r} is not a duration such as 01:30:00")
    hours, minutes, seconds = map(int, match.groups())
    return timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _parse_start(row: dict, tz: Optional[ZoneInfo]) -> datetime:
    text = f"{row['Start date'].strip()} {row['Start time'].strip()}"
    local = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    # Without a zone, astimezone() takes the time as local to this computer.
    return local.replace(tzinfo=tz).astimezone(timezone.utc)


def parse_toggl_csv(path: Path, tz: Optional[ZoneInfo] = None) -> list[dict]:
    """Read the entries of a Detailed report; the times are in `tz` or this computer's zone."""
    entries = []
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            missing = [c for c in NEEDED if c not in (reader.fieldnames or [])]
            if missing:
                raise ExportError(
                    f"This file has no column {' and no column '.join(missing)}. "
                    "It has to be the CSV export of Toggl Track's Detailed report."
                )
            for row in reader:
                if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
                    continue  # an empty line
                try:
                    if not (row["Start date"] or "").strip():
                        raise ValueError("it has no start date")
                    start = _parse_start(row, tz)
                    duration = parse_duration(row["Duration"] or "")
                except (ValueError, AttributeError) as e:
                    raise ExportError(
                        f"Line {reader.line_num}: {e}. If you saved the file again in a "
                        "spreadsheet program, use the one from Toggl. Nothing was imported."
                    )
                if not duration:
                    continue
                text = {k: (v or "").strip() for k, v in row.items() if isinstance(k, str)}
                entries.append(
                    {
                        "start": start,
                        "duration": duration,
                        "user": text.get("User", ""),
                        "data": {
                            "app": text.get("Project") or "(no project)",
                            "title": text.get("Description") or "(no description)",
                            "client": text.get("Client", ""),
                            "task": text.get("Task", ""),
                            "tags": text.get("Tags", ""),
                            "billable": text.get("Billable", "").lower() == "yes",
                        },
                    }
                )
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise ExportError(f"Cannot read {path}: {e}")
    return entries


def _only_user(entries: list[dict], user: Optional[str]) -> list[dict]:
    """A workspace's report can hold the time of several people; import one of them."""
    users = sorted({e["user"] for e in entries})
    if user is not None:
        entries = [e for e in entries if e["user"] == user]
    elif len(users) > 1:
        raise ExportError(
            f"This file has the time of several people: {', '.join(users)}. "
            'Add --user "NAME" to choose one.'
        )
    if not entries:
        raise ExportError("There are no time entries to import in this file.")
    return entries


def _load(file: Path, tz_name: Optional[str], user: Optional[str]) -> list[dict]:
    try:
        tz = ZoneInfo(tz_name) if tz_name else None
    except (KeyError, ValueError, OSError):
        console.print(f"[red]Unknown time zone {escape(str(tz_name))}. Example: Europe/Stockholm[/red]")
        raise typer.Exit(1)
    try:
        return _only_user(parse_toggl_csv(file, tz), user)
    except ExportError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(1)


def _format_duration(duration: timedelta) -> str:
    minutes, seconds = divmod(int(duration.total_seconds()), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m {seconds:02d}s"


def _event(start: datetime, duration: timedelta, data: dict) -> dict:
    return {"timestamp": start.isoformat(), "duration": duration.total_seconds(), "data": data}


def _start(event: dict) -> datetime:
    return datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))


def _key(event: dict) -> tuple:
    return _start(event), round(event["duration"]), json.dumps(event["data"], sort_keys=True)


def active_periods(events: list[dict]) -> list[dict]:
    """The time covered by any entry, each moment once, as "not away" events."""
    periods: list[list[datetime]] = []
    for event in sorted(events, key=_start):
        start = _start(event)
        end = start + timedelta(seconds=event["duration"])
        if periods and start <= periods[-1][1]:
            periods[-1][1] = max(periods[-1][1], end)
        else:
            periods.append([start, end])
    return [_event(start, end - start, {"status": "not-afk"}) for start, end in periods]


class Bucket:
    def __init__(self, aw_url: str, name: str, bucket_type: str) -> None:
        self.url = f"{aw_url}/0/buckets/{name}"
        body = {"client": "aw-import-toggl", "type": bucket_type, "hostname": HOST}
        resp = requests.post(self.url, json=body, timeout=10)
        if resp.status_code != 304:  # 304: the bucket exists
            resp.raise_for_status()

    def events(self) -> list[dict]:
        resp = requests.get(f"{self.url}/events", params={"limit": -1}, timeout=300)
        resp.raise_for_status()
        return resp.json()

    def add_missing(self, events: list[dict], stored: list[dict]) -> int:
        """Add the events that are not stored yet, and return how many."""
        have = Counter(map(_key, stored))
        new = []
        for event in events:
            key = _key(event)
            if have[key]:
                have[key] -= 1
            else:
                new.append(event)
        for i in range(0, len(new), CHUNK):
            requests.post(
                f"{self.url}/events", json=new[i : i + CHUNK], timeout=300
            ).raise_for_status()
        return len(new)

    def replace(self, events: list[dict]) -> None:
        """Make the bucket hold exactly these events."""
        stored = self.events()
        wanted = set(map(_key, events))
        self.add_missing(events, stored)
        for event in stored:
            if _key(event) not in wanted:
                requests.delete(f"{self.url}/events/{event['id']}", timeout=10).raise_for_status()


FILE = typer.Argument(..., help="The CSV export of Toggl Track's Detailed report")
TIMEZONE = typer.Option(
    None, "--timezone", help="Time zone set in Toggl, if not this computer's, e.g. Europe/Stockholm"
)
USER = typer.Option(None, "--user", help="Whose time, if the file has several people")


@app.command()
def preview(
    file: Path = FILE,
    tz: Optional[str] = TIMEZONE,
    user: Optional[str] = USER,
    limit: int = typer.Option(20, "--limit", "-n", help="Max rows to show"),
    json_output: bool = typer.Option(False, "--json", help="Print all entries as JSON"),
) -> None:
    """Show what would be imported, without importing it."""
    entries = _load(file, tz, user)
    if json_output:
        print(json.dumps([_event(e["start"], e["duration"], e["data"]) for e in entries], indent=2))
        return

    table = Table(title=f"{len(entries)} time entries, the first {min(limit, len(entries))}")
    for column in ("Start", "Duration", "Project", "Description", "Tags"):
        table.add_column(column)
    for entry in entries[:limit]:
        start = entry["start"].astimezone(ZoneInfo(tz) if tz else None)
        table.add_row(
            f"{start:%Y-%m-%d %H:%M}",
            _format_duration(entry["duration"]),
            escape(entry["data"]["app"]),
            escape(entry["data"]["title"][:60]),
            escape(entry["data"]["tags"]),
        )
    console.print(table)
    total = sum((e["duration"] for e in entries), timedelta())
    console.print(f"Total: {_format_duration(total)}")


@app.command(name="import")
def import_data(
    file: Path = FILE,
    tz: Optional[str] = TIMEZONE,
    user: Optional[str] = USER,
    aw_url: str = typer.Option(AW_API, "--aw-url", help="ActivityWatch API URL"),
) -> None:
    """Import the time entries. Importing a file again adds only what is new."""
    entries = _load(file, tz, user)
    events = [_event(e["start"], e["duration"], e["data"]) for e in entries]
    try:
        bucket = Bucket(aw_url, *ENTRIES)
        added = bucket.add_missing(events, bucket.events())
        Bucket(aw_url, *ACTIVE).replace(active_periods(bucket.events()))
    except requests.ConnectionError:
        console.print(f"[red]Cannot connect to ActivityWatch at {aw_url}. Is it running?[/red]")
        raise typer.Exit(1)
    except requests.RequestException as e:
        console.print(f"[red]The import failed: {escape(str(e))}[/red]")
        raise typer.Exit(1)

    days = [e["start"].astimezone() for e in entries]
    console.print(f"[green]{len(events)} time entries, {added} of them new.[/green]")
    console.print(
        f'In ActivityWatch, click Activity, choose the device "{HOST}", and go to a day '
        f"between {min(days):%Y-%m-%d} and {max(days):%Y-%m-%d}."
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
