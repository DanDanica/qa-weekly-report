"""Build the standalone dashboard data: site/data.js from the weekly report files.

  python3 -m qa_report.build_site

Reads reports/<monday>.json (made by `python3 -m qa_report`) and writes
site/data.js. The site itself (site/index.html) is plain HTML, CSS and
JavaScript with no libraries and no server, so it works on any static host
(Vercel, Cloudflare Pages, Netlify, GitHub Pages, an internal server) or by
double-clicking index.html.

Privacy: by default only NUMBERS are published (hours, bug counts). The task and
issue titles stay out. Set "site": {"include_details": true} in config.json to
publish them too, but only once the site is behind a login.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .dashboard_rows import match_project
from .summary import github_daily, github_numbers, summary_for_week

WEEK_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def build(cfg, reports_dir, include_details):
    projects = cfg["projects"]
    weeks = []
    for path in sorted(Path(reports_dir).glob("*.json")):
        if not WEEK_FILE.match(path.stem):
            continue                                  # skips -sample and -dashboard files
        rep = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for pk, person in rep["people"].items():
            for s in person["sections"]:
                project = match_project(s["title"], projects)
                if not project and not s["metrics"]:
                    continue                                  # note-only sections (e.g. "no export found") stay local
                row = {"person": person["name"], "project": project or s["title"],
                       "source": s["source"], "metrics": s["metrics"]}
                if include_details:
                    row["items"] = s["items"]
                rows.append(row)
        full = summary_for_week(cfg, rep["week_start"], github_numbers(cfg, rep["people"].values()), github_daily(rep["people"].values()))
        weeks.append({"week_start": rep["week_start"], "week_end": rep["week_end"],
                      "rows": rows, "sample": rep.get("sample", False),
                      "summary": {"headline": full["headline"], "people": full["people"], "details": full["details"], "days": full["days"]}})   # generic labels only, never task titles
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "include_details": include_details,
        "people": [{"key": k, "name": p["name"]} for k, p in cfg["people"].items()],
        "projects": [{"name": n, "owner": cfg["people"].get(p.get("owner"), {}).get("name", "")}
                     for n, p in projects.items()],
        "weeks": [w for w in weeks if not w["sample"]],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_report.build_site")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--reports", default="reports")
    ap.add_argument("--out", default="site/data.js")
    args = ap.parse_args(argv)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    data = build(cfg, args.reports, bool(cfg.get("site", {}).get("include_details", False)))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("window.QA_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"Wrote {out}: {len(data['weeks'])} week(s), details {'included' if data['include_details'] else 'left out'}")


if __name__ == "__main__":
    main()
