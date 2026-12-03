"""Turns sections into the weekly report (Markdown and JSON). Fixed layout, no AI."""
from dataclasses import asdict

SOURCE_NAMES = {"github": "GitHub", "ess": "ESS"}


def _num(v):
    return f"{v:g}" if isinstance(v, float) else str(v)


def _esc(text):
    return " ".join(str(text).split()).replace("[", "(").replace("]", ")").replace("|", "/")


def summary_columns(data):
    cols = []
    for sections in data.values():
        for s in sections:
            for label in s.metrics:
                if label not in cols:
                    cols.append(label)
    return cols


def render_markdown(cfg, window, data, warnings, sample=False, summary=None):
    people = cfg["people"]
    lines = [f"# QA weekly report: {window.label}", ""]
    if sample:
        lines += ["> SAMPLE DATA. These numbers are made up to show the layout.", ""]

    if summary and summary.get("people") is not None and summary["headline"]:
        lines += ["## Summary", "", summary["headline"], ""]
        for sentence in summary["people"].values():
            lines += [f"- {sentence}"]
        lines.append("")
        for name, plines in summary.get("details_private", {}).items():
            if plines:
                lines += [f"### What {name} did", ""] + [f"- {l}" for l in plines] + [""]

    if summary and summary.get("days_private"):
        lines += ["## Day by day", ""]
        for day in summary["days_private"]:
            lines += [f"### {day['label']}", ""]
            if not day["people"]:
                lines += ["- No entries recorded.", ""]
                continue
            for name, info in day["people"].items():
                lines += [f"- **{name}**" + (f", {info['hours']:g} h" if info["hours"] else "")]
                lines += [f"  - {l}" for l in info["lines"]]
            lines.append("")

    cols = summary_columns(data)
    if cols:
        lines += ["## Team summary", "", "| Person | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
        for pk, person in people.items():
            totals = {c: 0 for c in cols}
            for s in data.get(pk, []):
                for k, v in s.metrics.items():
                    totals[k] += v
            lines.append(f"| {person['name']} | " + " | ".join(_num(totals[c]) for c in cols) + " |")
        lines.append("")

    owners = {}
    for project, pcfg in cfg["projects"].items():
        owners.setdefault(pcfg.get("owner"), []).append(project)

    for pk, person in people.items():
        lines += [f"## {person['name']}", ""]
        mine = owners.get(pk)
        if mine:
            lines += [f"Person in charge of: {', '.join(mine)}", ""]
        sections = data.get(pk, [])
        if not any(s.has_activity() or s.note for s in sections):
            lines += ["No activity recorded from the connected sources this week.", ""]
            continue
        for s in sections:
            if not (s.has_activity() or s.note):
                continue
            src = SOURCE_NAMES.get(s.source, s.source)
            lines += [f"### {s.title}" + ("" if s.title == src else f" ({src})"), ""]
            shown = [f"{k}: {_num(v)}" for k, v in s.metrics.items() if v]
            if shown:
                lines += ["- " + " | ".join(shown)]
            if s.note:
                lines += [f"- Note: {s.note}"]
            for it in s.items:
                if it.heading:
                    lines += ["", f"**{it.text}**", ""]
                elif it.url:
                    lines += [f"- [{_esc(it.text)}]({it.url})"]
                else:
                    lines += [f"- {_esc(it.text)}"]
            lines.append("")

    if warnings:
        lines += ["## Warnings", ""] + [f"- {_esc(w)}" for w in warnings] + [""]
    lines += ["---", "Generated automatically from the connected sources. Nothing here is written by a person or by AI."]
    return "\n".join(lines) + "\n"


def to_json(cfg, window, data, warnings, sample=False):
    return {
        "week_start": f"{window.start:%Y-%m-%d}",
        "week_end": f"{window.friday:%Y-%m-%d}",
        "through": f"{window.last_day:%Y-%m-%d}",
        "sample": sample,
        "people": {
            pk: {"name": cfg["people"][pk]["name"], "sections": [asdict(s) for s in data.get(pk, [])]}
            for pk in cfg["people"]
        },
        "warnings": warnings,
    }
