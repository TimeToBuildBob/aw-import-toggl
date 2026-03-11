# aw-import-toggl

Import [Toggl Track](https://toggl.com/track/) time entries into [ActivityWatch](https://activitywatch.net).

This lets you migrate your historical Toggl data to ActivityWatch, or back-fill ActivityWatch with time tracked in Toggl before your switch.

## What you get

- **Preview** your Toggl export before touching ActivityWatch
- **Import** all entries into a dedicated `aw-import-toggl` bucket
- Rich terminal output with project/duration summaries
- JSON output for piping to `jq` or other tools
- Dry-run mode for safety
- Works with both production AW server (port 5600) and testing (port 5666)

## Requirements

- Python 3.10+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- ActivityWatch running locally

## Installation

```bash
# With uv (recommended)
uv tool install aw-import-toggl

# Or from source
git clone https://github.com/TimeToBuildBob/aw-import-toggl
cd aw-import-toggl
uv sync
source .venv/bin/activate
```

## Exporting from Toggl Track

1. Log into [toggl.com/track](https://toggl.com/track/)
2. Go to **Reports** → **Detailed**
3. Set your date range (e.g. "This year" or a custom range)
4. Click **Export** → **Download CSV**

The downloaded file (`Toggl_time_entries_*.csv`) is what you pass to this tool.

## Usage

### Preview your data

```bash
aw-import-toggl preview Toggl_time_entries_2024.csv
```

Output:
```
Found 1,247 time entries in Toggl_time_entries_2024.csv

              Toggl Entries (first 20)
┏━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┓
┃ Start            ┃ Duration ┃ Project      ┃ Description                   ┃ Tags     ┃
┡━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━┩
│ 2024-01-15 09:00 │  1h 30m  │ My Project   │ Implement authentication       │ backend  │
│ 2024-01-15 11:00 │     45m  │ My Project   │ Code review                   │ review   │
│ ...              │          │              │                               │          │
└──────────────────┴──────────┴──────────────┴───────────────────────────────┴──────────┘

Total duration: 312:47:23
Projects: Client Work, Internal, My Project
```

### Preview as JSON

```bash
aw-import-toggl preview Toggl_time_entries_2024.csv --json | jq '.[] | .project' | sort | uniq -c
```

### Dry run

```bash
aw-import-toggl import Toggl_time_entries_2024.csv --dry-run
```

### Import into ActivityWatch

Make sure ActivityWatch is running, then:

```bash
aw-import-toggl import Toggl_time_entries_2024.csv
```

This creates a bucket named `aw-import-toggl` containing all your time entries.

### Import into a custom bucket

```bash
aw-import-toggl import Toggl_time_entries_2024.csv --bucket toggl-2024
```

### Use testing server

```bash
aw-import-toggl import Toggl_time_entries_2024.csv --testing
```

## Event format

Events are inserted with type `toggl.timeentry` and the following data fields:

```json
{
  "description": "Implement authentication",
  "project": "My Project",
  "client": "Client Name",
  "task": "Backend work",
  "tags": ["backend", "feature"],
  "billable": true,
  "user": "John Doe"
}
```

## Viewing in ActivityWatch

After importing, open the ActivityWatch dashboard and look for the `aw-import-toggl` bucket in the bucket list. You can build custom queries in the Query2 API or use the Timeline view to see your imported data.

## Related tools

- [aw-import-screentime](https://github.com/ActivityWatch/aw-import-screentime) — Import Apple Screen Time data
- [aw-import-ical](https://github.com/ActivityWatch/aw-import-ical) — Import calendar events
- [aw-importer-smartertime](https://github.com/ActivityWatch/aw-importer-smartertime) — Import SmarterTime exports
- [wakatime-aw-connector](https://github.com/nicktendo/wakatime-aw-connector) — WakaTime integration

## License

MIT
