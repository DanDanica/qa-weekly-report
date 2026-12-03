"""ESS weekly report, read from an exported CSV file.

PROVISIONAL: the ESS export format is not known yet. This reads a simple CSV
and lists its rows as they are. Once you have a real export, adjust COLUMNS
below (or send me a sample and I'll fit it).

Where the files go:   ess/<week-start>/<person-key>.csv
Example:              ess/2026-11-30/angelica.csv

Recognised columns (case-insensitive, any order, extra columns ignored):
  date, activity (or task / description), hours
"""
import csv
from pathlib import Path

from ..models import Item, Section

COLUMNS = {
    "date": ("date", "day"),
    "activity": ("activity", "task", "description", "work", "details"),
    "hours": ("hours", "hrs", "duration"),
}


def _pick(row, names):
    for key, value in row.items():
        if key and key.strip().lower() in names:
            return (value or "").strip()
    return ""


def sections_from_json(data):
    """One section per project from ess/<monday>/<person>.json (written by ess_fetch)."""
    by_project = {}
    for r in data.get("rows", []):
        by_project.setdefault(r["project"] or "(no project)", []).append(r)
    sections = []
    for project, rows in by_project.items():
        hours = sum(r["hours"] for r in rows)
        testing = sum(r["hours"] for r in rows if r["type"].lower() == "testing")
        metrics = {"ESS hours": round(hours, 2), "Testing hours": round(testing, 2), "ESS entries": len(rows)}
        items = [Item(f"{r['date']} {r['type']}: {r['title']} ({r['hours']:g}h)") for r in sorted(rows, key=lambda x: x["date"])]
        sections.append(Section(source="ess", title=project, metrics=metrics, items=items))
    return sections


def collect(cfg, window, warn):
    folder = Path(cfg.get("ess", {}).get("folder", "ess")) / f"{window.start:%Y-%m-%d}"
    out = {}
    for pk in cfg["people"]:
        jpath = folder / f"{pk}.json"
        if jpath.exists():
            import json
            out[pk] = sections_from_json(json.loads(jpath.read_text(encoding="utf-8")))
            continue
        path = folder / f"{pk}.csv"
        if not path.exists():
            out[pk] = [Section(source="ess", title="ESS", note=f"No ESS export found for this week ({jpath} or {path}).")]
            continue
        items, hours, rows = [], 0.0, 0
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                date, activity, hrs = (_pick(row, COLUMNS[k]) for k in ("date", "activity", "hours"))
                if not (date or activity or hrs):
                    continue
                rows += 1
                try:
                    hours += float(hrs) if hrs else 0.0
                except ValueError:
                    warn(f"{path}: hours value '{hrs}' is not a number")
                items.append(Item(" - ".join(x for x in (date, activity, f"{hrs}h" if hrs else "") if x)))
        metrics = {"ESS entries": rows}
        if hours:
            metrics["ESS hours"] = round(hours, 2)
        out[pk] = [Section(source="ess", title="ESS", metrics=metrics, items=items)]
    return out
