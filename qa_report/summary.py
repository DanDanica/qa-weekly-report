"""A written summary of the week, built from fixed sentence templates. No AI.

The same data always gives the same text. There are two levels:

  public   numbers only (hours, projects, days). Safe for the GitHub Pages site.
  private  adds "Main activities" from ESS task titles. Used in the local
           reports/<monday>.md only, never published.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from .dashboard_rows import match_project


def _h(x):
    return f"{x:g}"


def _date(iso, year=False):
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{d:%b} {d.day}" + (f", {d.year}" if year else "")


def load_week(cfg, week_start):
    """{person_key: parsed ess json or None} for one week."""
    folder = Path(cfg.get("ess", {}).get("folder", "ess")) / week_start
    out = {}
    for key in cfg["people"]:
        p = folder / f"{key}.json"
        out[key] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    return out


def previous_monday(week_start):
    return (datetime.strptime(week_start, "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")


def _totals(ess):
    rows = ess["rows"]
    hours = sum(ess["day_totals"].values()) if ess["day_totals"] else sum(r["hours"] for r in rows)
    testing = sum(r["hours"] for r in rows if r["type"].lower() == "testing")
    return hours, testing


def _by_project(ess, cfg=None):
    d = {}
    for r in ess["rows"]:
        name = (match_project(r["project"], cfg["projects"]) if cfg else None) or r["project"] or "(no project)"
        d[name] = d.get(name, 0) + r["hours"]
    return sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))


def _join(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def person_sentence(name, ess, cfg=None):
    hours, testing = _totals(ess)
    if not ess["rows"] or hours == 0:
        return f"{name} has no hours logged this week."
    days = sum(1 for h in ess["day_totals"].values() if h > 0)
    projects = _by_project(ess, cfg)
    s = f"{name} logged {_h(hours)} hours over {days} day{'s' if days != 1 else ''}"
    if len(projects) == 1:
        s += f", all on {projects[0][0]}."
    else:
        top = [f"{p} ({_h(h)} h)" for p, h in projects[:3]]
        more = len(projects) - 3
        rest = top[1:] + ([f"{more} more project{'s' if more != 1 else ''}"] if more > 0 else [])
        s += f", mostly on {top[0]}"
        if rest:
            s += f", followed by {_join(rest)}"
        s += "."
    pct = round(testing / hours * 100) if hours else 0
    s += f" Testing was {pct}% of the time."
    other = {}
    for r in ess["rows"]:
        if r["type"].lower() != "testing":
            other[r["type"]] = other.get(r["type"], 0) + r["hours"]
    if other:
        s += " Other work: " + _join([f"{t} ({_h(h)} h)" for t, h in sorted(other.items(), key=lambda kv: -kv[1])]) + "."
    return s


# ---- what each person did, project by project -------------------------------------------
# Public labels: fixed keyword rules turn a task title into a GENERIC activity name, so the
# website never shows the title itself. Anything not recognised falls back to its work type.
CATEGORY_RULES = [
    (r"confirmation of bug|bug fix|confirm.*fix", "bug-fix confirmation"),
    (r"creation of bug|bug/feature|create.*ticket|ticket creation", "testing and ticket creation"),
    (r"follow-?up|discussion", "ticket follow-up and discussion"),
    (r"deploy", "deployment testing"),
    (r"regression", "regression testing"),
    (r"upgrade|migration", "upgrade testing"),
    (r"meeting|demo|call", "meetings"),
    (r"document|manual|specification|spec\b", "documentation"),
]


def category(title, work_type):
    t = title.lower()
    for pattern, label in CATEGORY_RULES:
        if re.search(pattern, t):
            return label
    return {"testing": "other testing"}.get(work_type.lower(), f"{work_type.lower()} work" if work_type else "other work")


def _gh_clause(m):
    parts = []
    for key, verb in (("Bugs opened", "opened"), ("Bugs verified", "verified")):
        n = int(m.get(key) or 0)
        if n:
            parts.append(f"{verb} {n} bug{'s' if n != 1 else ''}")
    other = int(m.get("Issues opened") or 0) - int(m.get("Bugs opened") or 0)
    if other > 0:
        parts.append(f"opened {other} other ticket{'s' if other != 1 else ''}")
    if m.get("PRs merged"):
        parts.append(f"merged {int(m['PRs merged'])} PR{'s' if int(m['PRs merged']) != 1 else ''}")
    if m.get("PR reviews"):
        parts.append(f"{int(m['PR reviews'])} PR review{'s' if int(m['PR reviews']) != 1 else ''}")
    return (" On GitHub: " + ", ".join(parts) + ".") if parts else ""


def _days(rows):
    seen = []
    for r in sorted(rows, key=lambda x: x["date"]):
        d = datetime.strptime(r["date"], "%Y-%m-%d").strftime("%a")
        if d not in seen:
            seen.append(d)
    return ", ".join(seen)


def project_lines(cfg, person_name, ess, gh, private, max_titles=6):
    """One line per project: what was done there, from ESS rows plus GitHub numbers."""
    by_project = {}
    for r in (ess["rows"] if ess else []):
        by_project.setdefault(match_project(r["project"], cfg["projects"]) or r["project"] or "(no project)", []).append(r)
    lines = []
    for project, rows in sorted(by_project.items(), key=lambda kv: -sum(r["hours"] for r in kv[1])):
        hours = sum(r["hours"] for r in rows)
        groups = {}
        for r in rows:
            if private:
                key = " ".join(r["title"].lower().split())
                label = " ".join(r["title"].split())
            else:
                label = key = r.get("category") or category(r["title"], r["type"])
            g = groups.setdefault(key, {"label": label, "hours": 0.0, "rows": []})
            g["hours"] += r["hours"]
            g["rows"].append(r)
        ordered = sorted(groups.values(), key=lambda g: (-g["hours"], g["label"]))
        shown = ordered[:max_titles]
        parts = [f"{g['label']} ({_h(g['hours'])} h" + (f": {_days(g['rows'])}" if private else "") + ")" for g in shown]
        if len(ordered) > len(shown):
            parts.append(f"{len(ordered) - len(shown)} more")
        sep = "; " if private else ", "
        lines.append(f"{project}, {_h(hours)} h: " + sep.join(parts) + "." + _gh_clause(gh.get((person_name, project), {})))
    for (name, project), m in (gh or {}).items():          # GitHub activity on projects with no ESS rows
        if name == person_name and project not in by_project and _gh_clause(m):
            lines.append(f"{project}: no ESS hours." + _gh_clause(m))
    return lines


def github_daily(report_people):
    """{(person name, date): {metric: n}} summed over projects, from the GitHub sections of a report."""
    out = {}
    for person in report_people:
        for sec in person["sections"]:
            if sec["source"] != "github":
                continue
            for day, m in (sec.get("daily") or {}).items():
                tot = out.setdefault((person["name"], day), {})
                for k, v in m.items():
                    tot[k] = tot.get(k, 0) + v
    return out


def _gh_day_clause(m):
    parts = []
    for key, text in (("Bugs opened", "opened {n} bug{s}"), ("Bugs verified", "verified {n} bug{s}"),
                      ("Other tickets", "opened {n} other ticket{s}")):
        n = int(m.get(key) or 0)
        if n:
            parts.append(text.format(n=n, s="" if n == 1 else "s"))
    return "GitHub: " + ", ".join(parts) + "." if parts else ""


def daily_view(cfg, week_start, ess_by_person, gh_day, private):
    """Day by day, newest first: what each person did, and the GitHub activity that day."""
    names = {k: p["name"] for k, p in cfg["people"].items()}
    have = {k: e for k, e in ess_by_person.items() if e is not None}
    if not have:
        return []
    through = max((e.get("through") or e["week_end"]) for e in have.values())
    start = datetime.strptime(week_start, "%Y-%m-%d")
    dates = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]
    dates += sorted({r["date"] for e in have.values() for r in e["rows"]} - set(dates))   # weekend work
    days = []
    for d in sorted(dates, reverse=True):
        if d > through:
            continue                                                                   # the future
        people = {}
        for key, e in have.items():
            rows = [r for r in e["rows"] if r["date"] == d]
            gh = _gh_day_clause(gh_day.get((names[key], d), {}))
            if not rows and not gh:
                continue
            by_proj = {}
            for r in rows:
                by_proj.setdefault(match_project(r["project"], cfg["projects"]) or r["project"] or "(no project)", []).append(r)
            lines = []
            for proj, rs in sorted(by_proj.items(), key=lambda kv: -sum(r["hours"] for r in kv[1])):
                groups = {}
                for r in rs:
                    label = " ".join(r["title"].split()) if private else (r.get("category") or category(r["title"], r["type"]))
                    groups[label] = groups.get(label, 0) + r["hours"]
                parts = [f"{l} ({_h(h)} h)" for l, h in sorted(groups.items(), key=lambda kv: (-kv[1], kv[0]))]
                lines.append(f"{proj}, {_h(sum(r['hours'] for r in rs))} h: " + ("; " if private else ", ").join(parts) + ".")
            if gh:
                lines.append(gh)
            people[names[key]] = {"hours": round(sum(r["hours"] for r in rows), 2), "lines": lines}
        dt = datetime.strptime(d, "%Y-%m-%d")
        days.append({"date": d, "label": f"{dt:%a} {dt:%b} {dt.day}", "people": people})
    return days


def main_activities(ess, limit=5):
    """Private: the biggest tasks by hours, grouping entries that share a title."""
    d, label = {}, {}
    for r in ess["rows"]:
        k = " ".join(r["title"].lower().split())
        d[k] = d.get(k, 0) + r["hours"]
        label.setdefault(k, " ".join(r["title"].split()))
    top = sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [(label[k], h) for k, h in top]


def summarize(cfg, week_start, ess_by_person, prev_by_person=None, gh=None, gh_day=None):
    names = {k: p["name"] for k, p in cfg["people"].items()}
    have = {k: e for k, e in ess_by_person.items() if e is not None}
    week_end = next((e["week_end"] for e in have.values()), None)
    if not have or week_end is None:
        return {"headline": "No activity has been recorded for this week yet.", "people": {}, "activities": {}, "details": {}, "details_private": {}, "days": [], "days_private": []}

    hours = testing = 0.0
    projects = set()
    for e in have.values():
        h, t = _totals(e)
        hours += h
        testing += t
        projects |= {r["project"] for r in e["rows"] if r["project"]}
    n = len(have)
    head = (f"In the week of {_date(week_start)} to {_date(week_end, year=True)}, "
            f"{n} QA{'s' if n != 1 else ''} logged {_h(round(hours, 2))} hours "
            f"({_h(round(testing, 2))} testing, {round(testing / hours * 100) if hours else 0}%) "
            f"across {len(projects)} project{'s' if len(projects) != 1 else ''}.")
    through = max((e.get("through") or e["week_end"]) for e in have.values())
    today = datetime.now(timezone(timedelta(hours=cfg.get("timezone_offset_hours", 8)))).strftime("%Y-%m-%d")
    in_progress = through < week_end or today <= week_end                     # not over until Friday has ended
    if in_progress:
        head += f" The week is still in progress (updated through {_date(through)})."
    elif prev_by_person:
        prev = sum(_totals(e)[0] for e in prev_by_person.values() if e)
        if prev:
            diff = round(hours - prev, 2)
            head += (f" That is {_h(abs(diff))} hours {'more' if diff > 0 else 'fewer'} than the previous week ({_h(round(prev, 2))})."
                     if diff else f" That is the same as the previous week ({_h(round(prev, 2))}).")
    missing = [names[k] for k, e in ess_by_person.items() if e is None]
    if missing:
        head += f" No data yet for {_join(missing)}."

    return {
        "headline": head,
        "people": {names[k]: person_sentence(names[k], e, cfg) for k, e in have.items()},
        "activities": {names[k]: main_activities(e) for k, e in have.items()},
        "details": {names[k]: project_lines(cfg, names[k], e, gh or {}, False) for k, e in have.items()},
        "details_private": {names[k]: project_lines(cfg, names[k], e, gh or {}, True) for k, e in have.items()},
        "days": daily_view(cfg, week_start, ess_by_person, gh_day or {}, False),
        "days_private": daily_view(cfg, week_start, ess_by_person, gh_day or {}, True),
    }


def github_numbers(cfg, report_people):
    """{(person name, project): metrics} from the GitHub sections of a weekly report."""
    out = {}
    for person in report_people:
        for sec in person["sections"]:
            if sec["source"] == "github":
                out[(person["name"], match_project(sec["title"], cfg["projects"]) or sec["title"])] = sec["metrics"]
    return out


def summary_for_week(cfg, week_start, gh=None, gh_day=None):
    prev = load_week(cfg, previous_monday(week_start))
    return summarize(cfg, week_start, load_week(cfg, week_start), prev if any(prev.values()) else None, gh, gh_day)
