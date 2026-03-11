"""
Import Toggl Track time entries into ActivityWatch.

Toggl Track exports detailed reports as CSV via:
  Reports > Detailed > Export as CSV

CSV columns (Toggl Track):
  User, Email, Client, Project, Task, Description, Billable,
  Start date, Start time, End date, End time, Duration, Tags, Amount (USD)

Dates: YYYY-MM-DD, Times: HH:MM:SS, Durations: HH:MM:SS
"""

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    help="Import Toggl Track time entries into ActivityWatch.",
    no_args_is_help=True,
)
console = Console()

DEFAULT_BUCKET_ID = "aw-import-toggl"
EVENT_TYPE = "toggl.timeentry"


def parse_duration(duration_str: str) -> timedelta:
    """Parse HH:MM:SS duration string into timedelta."""
    parts = duration_str.strip().split(":")
    if len(parts) == 3:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), int(parts[2])
    elif len(parts) == 2:
        hours, minutes, seconds = 0, int(parts[0]), int(parts[1])
    else:
        raise ValueError(f"Cannot parse duration: {duration_str!r}")
    return timedelta(hours=hours, minutes=minutes, seconds=seconds)


def parse_toggl_csv(file_path: Path) -> list[dict]:
    """
    Parse a Toggl Track detailed report CSV export.

    Returns a list of dicts with normalized fields.
    Skips summary/total rows that Toggl appends at the end of exports.
    """
    entries: list[dict] = []
    with open(file_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            console.print("[red]Error: empty or invalid CSV file.[/red]")
            raise typer.Exit(1)

        for i, row in enumerate(reader, start=2):
            # Toggl appends a summary row at the end with empty Start date
            if not row.get("Start date", "").strip():
                continue
            if not row.get("Start time", "").strip():
                continue
            # Skip header-like rows that sneak in (edge case)
            if row.get("Start date", "").strip() == "Start date":
                continue

            try:
                start_dt = datetime.strptime(
                    f"{row['Start date'].strip()} {row['Start time'].strip()}",
                    "%Y-%m-%d %H:%M:%S",
                ).replace(tzinfo=timezone.utc)
                duration = parse_duration(row["Duration"])
            except (ValueError, KeyError) as e:
                console.print(f"[yellow]Warning: skipping row {i}: {e}[/yellow]")
                continue

            tags_raw = (row.get("Tags") or "").strip()
            tags = [t.strip() for t in tags_raw.split(",") if t.strip()] if tags_raw else []

            entries.append(
                {
                    "timestamp": start_dt,
                    "duration": duration,
                    "description": (row.get("Description") or "").strip(),
                    "project": (row.get("Project") or "").strip(),
                    "client": (row.get("Client") or "").strip(),
                    "task": (row.get("Task") or "").strip(),
                    "tags": tags,
                    "billable": (row.get("Billable") or "").strip().lower() in ("yes", "true", "1"),
                    "user": (row.get("User") or "").strip(),
                }
            )

    return entries


@app.command()
def preview(
    file: Path = typer.Argument(..., help="Path to Toggl Track CSV export file"),
    limit: int = typer.Option(20, "--limit", "-n", help="Max rows to show"),
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Preview time entries from a Toggl CSV export without importing."""
    entries = parse_toggl_csv(file)
    if not entries:
        console.print("[yellow]No entries found in file.[/yellow]")
        raise typer.Exit(0)

    if json_output:
        output = [
            {
                "timestamp": e["timestamp"].isoformat(),
                "duration_seconds": int(e["duration"].total_seconds()),
                **{k: v for k, v in e.items() if k not in ("timestamp", "duration")},
            }
            for e in entries[:limit]
        ]
        print(json.dumps(output, indent=2))
        return

    console.print(f"[green]Found {len(entries)} time entries in {file.name}[/green]\n")

    table = Table(title=f"Toggl Entries (first {min(limit, len(entries))})")
    table.add_column("Start", style="cyan", no_wrap=True)
    table.add_column("Duration", justify="right")
    table.add_column("Project", style="blue")
    table.add_column("Description")
    table.add_column("Tags", style="dim")

    for entry in entries[:limit]:
        h, rem = divmod(int(entry["duration"].total_seconds()), 3600)
        m, s = divmod(rem, 60)
        dur = f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"
        table.add_row(
            entry["timestamp"].strftime("%Y-%m-%d %H:%M"),
            dur,
            entry["project"] or "—",
            (entry["description"] or "—")[:60],
            ", ".join(entry["tags"]) or "—",
        )

    console.print(table)

    total = sum((e["duration"] for e in entries), timedelta())
    projects = sorted({e["project"] for e in entries if e["project"]})
    console.print(f"\n[bold]Total duration:[/bold] {total}")
    if projects:
        console.print(f"[bold]Projects:[/bold] {', '.join(projects)}")


@app.command(name="import")
def import_data(
    file: Path = typer.Argument(..., help="Path to Toggl Track CSV export file"),
    bucket_id: str = typer.Option(
        DEFAULT_BUCKET_ID, "--bucket", "-b", help="ActivityWatch bucket ID"
    ),
    testing: bool = typer.Option(
        False, "--testing", help="Use testing AW server (port 5666)"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Parse and validate without importing"
    ),
) -> None:
    """Import Toggl Track time entries into an ActivityWatch bucket."""
    # Import here to keep CLI fast when aw-client isn't installed
    try:
        from aw_client import ActivityWatchClient
        from aw_core.models import Event
    except ImportError:
        console.print("[red]Error: aw-client not installed. Run: pip install aw-client[/red]")
        raise typer.Exit(1)

    entries = parse_toggl_csv(file)
    if not entries:
        console.print("[yellow]No entries to import.[/yellow]")
        raise typer.Exit(0)

    total = sum((e["duration"] for e in entries), timedelta())
    projects = sorted({e["project"] for e in entries if e["project"]})
    console.print(f"[green]Parsed {len(entries)} entries[/green] (total: {total})")
    if projects:
        console.print(f"Projects: {', '.join(projects)}")

    if dry_run:
        console.print("[yellow]Dry run — skipping import.[/yellow]")
        console.print(f"Would create bucket [bold]{bucket_id}[/bold] and insert {len(entries)} events.")
        return

    client = ActivityWatchClient("aw-import-toggl", testing=testing)
    client.create_bucket(bucket_id, event_type=EVENT_TYPE)
    console.print(f"Bucket [bold]{bucket_id}[/bold] ready.")

    events = [
        Event(
            timestamp=e["timestamp"],
            duration=e["duration"],
            data={
                "description": e["description"],
                "project": e["project"],
                "client": e["client"],
                "task": e["task"],
                "tags": e["tags"],
                "billable": e["billable"],
                "user": e["user"],
            },
        )
        for e in entries
    ]

    client.insert_events(bucket_id, events)
    console.print(
        f"[green]✓ Imported {len(events)} events into bucket [bold]{bucket_id}[/bold][/green]"
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
