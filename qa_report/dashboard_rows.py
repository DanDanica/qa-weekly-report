"""Turn the ESS week file into one dashboard report per project. No AI, no typing.

  python3 -m qa_report.dashboard_rows --week-start 2026-11-23

Writes reports/<monday>-dashboard.json: a list of {"doc_id", "data"} entries,
the same shape the QA Weekly Dashboard stores.
"""
import argparse
import json
import re
from datetime import datetime
from pathlib import Path

CAP = 1500   # the dashboard shows at most this many characters per field


def match_project(ess_name, projects):
    """'Osusume!Sapporo!' -> 'Osusume' (the configured project whose name it starts with)."""
    flat = re.sub(r"[^a-z0-9]", "", ess_name.lower())
    best = None
    for name in projects:
        key = re.sub(r"[^a-z0-9]", "", name.lower())
        if flat.startswith(key) and (best is None or len(key) > len(re.sub(r"[^a-z0-9]", "", best.lower()))):
            best = name
    return best


def slug(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _lines(rows):
    out = []
    for r in sorted(rows, key=lambda x: x["date"]):
        d = datetime.strptime(r["date"], "%Y-%m-%d")
        out.append(f"{d:%b} {d.day}: {r['title']} ({r['hours']:g}h)")
    text = "\n".join(out)
    return text if len(text) <= CAP else text[: CAP - 1] + "…"


def build(cfg, ess, saved_at):
    person_key = ess["person"]
    person = cfg["people"][person_key]["name"]
    by_project, skipped = {}, {}
    for r in ess["rows"]:
        name = match_project(r["project"], cfg["projects"])
        if name:
            by_project.setdefault(name, []).append(r)
        else:
            skipped[r["project"]] = skipped.get(r["project"], 0) + r["hours"]
    docs = []
    for name, rows in by_project.items():
        testing = [r for r in rows if r["type"].lower() == "testing"]
        other = [r for r in rows if r["type"].lower() != "testing"]
        docs.append({
            "doc_id": f"{ess['week_start']}_{slug(name)}_{person_key}",
            "data": {
                "project_id": slug(name), "week": ess["week_start"], "author": person, "source": "ESS",
                "hours": round(sum(r["hours"] for r in rows), 2),
                "testing_hours": round(sum(r["hours"] for r in testing), 2),
                "entries": len(rows),
                "tested": _lines(testing), "improved": _lines(other), "next": "", "blockers": "",
                "saved_at": saved_at,
            },
        })
    return docs, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_report.dashboard_rows")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--week-start", required=True)
    args = ap.parse_args(argv)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    folder = Path(cfg.get("ess", {}).get("folder", "ess")) / args.week_start
    docs, skipped = [], {}
    for path in sorted(folder.glob("*.json")):
        d, s = build(cfg, json.loads(path.read_text(encoding="utf-8")), datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"))
        docs += d
        skipped.update(s)
    out = Path("reports") / f"{args.week_start}-dashboard.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(docs, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(docs)} dashboard reports -> {out}")
    for name, h in skipped.items():
        print(f"not a QA dashboard project, left out: {name} ({h:g} h)")


if __name__ == "__main__":
    main()
