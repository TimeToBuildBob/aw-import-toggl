# aw-import-toggl

Import the time you tracked in [Toggl Track](https://toggl.com/track/) into [ActivityWatch](https://activitywatch.net).

Your Toggl history appears in ActivityWatch as a device of its own, `toggl`, next to your computer. On the **Activity** page, projects take the place of programs and descriptions the place of window titles, so your categories can apply to them, too.

## 1. Export from Toggl

In Toggl Track, open **Reports**, then **Detailed**. Choose the dates you want and export the report as CSV. Toggl offers the CSV export only on its [paid plans](https://support.toggl.com/exporting-data); the PDF of the free plan can't be imported.

Import the file as Toggl made it. A spreadsheet program that saves it again changes the dates.

## 2. Import into ActivityWatch

You need ActivityWatch running, and [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches everything else. On Windows, open PowerShell, install uv with `winget install astral-sh.uv`, then close PowerShell and open it again.

Look at what would be imported, with the name of your file at the end:

```
uvx --from https://github.com/TimeToBuildBob/aw-import-toggl/archive/refs/heads/main.zip aw-import-toggl preview "Toggl_time_entries.csv"
```

And import it:

```
uvx --from https://github.com/TimeToBuildBob/aw-import-toggl/archive/refs/heads/main.zip aw-import-toggl import "Toggl_time_entries.csv"
```

In ActivityWatch, click **Activity**, choose the device `toggl`, and go to a day on which you used Toggl.

## Good to know

- **Time zone:** the file has local times and doesn't say where. They are read in your computer's time zone. If Toggl is set to another one, add it: `--timezone Europe/Stockholm`.
- **Several people:** if the file has the time of a whole team, add `--user "NAME"` to choose whose to import. One import holds one person's time; importing a second person adds it to the same two buckets, and deleting them (see below) undoes it.
- **Importing again** adds only what is new. An entry that you changed in Toggl after the first import is added next to the old one; to avoid that, undo the import first.
- **To undo an import,** delete the buckets `aw-import-toggl-window_toggl` and `aw-import-toggl-afk_toggl` on ActivityWatch's **Data** page. The first version of this tool made one called `aw-import-toggl`, with times shifted by your time zone; delete that one, too.
- Client, task, tags and the billable flag are kept with each entry. You see them on the **Timeline** page when you click an entry.
- Entries without any duration are left out.

## Tried with

Exports from 2016 to 2023, in ActivityWatch v0.14.6. If yours is refused, please [open an issue](https://github.com/TimeToBuildBob/aw-import-toggl/issues) with the first line of the file, which has only the column names.

## License

MIT
