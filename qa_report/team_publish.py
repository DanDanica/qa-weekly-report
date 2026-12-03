"""Put MY numbers on the shared site, and rebuild the page from everyone's numbers.

Every QA runs this on their own computer, once a day (it can be scheduled):

  python3 -m qa_report.team_publish --person danica               (ESS already read)
  py -m qa_report.team_publish --person angelica --fetch --env-dir .   (read ESS first)

What happens:
  1. (--fetch) read my ESS entries, read-only, with the .env on this computer.
  2. Make a PUBLIC-SAFE copy of my week: hours per day, project and generic
     activity label. Task titles, descriptions and ticket numbers are dropped.
  3. Read GitHub numbers for everyone if a token is available (GITHUB_TOKEN, or
     the GitHub CLI login). No token: GitHub numbers are simply left as they were.
  4. Pull the site repo, add my files, rebuild data.js from EVERYONE's files
     (mine plus what the others pushed), and push. Nobody imports anything.

The site repo is a dedicated clone (config.json "site": {"repo_dir": ...},
default ~/qa-weekly-site). It is reset to what is on GitHub before every run,
so never keep other work in it.
"""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .build_site import build
from .models import Section
from .render import to_json
from .sources import ess as ess_source
from .summary import category
from .window import week_window

KEEP = ("week_start", "week_end", "through", "person", "fetched_at", "day_totals")


def sanitize(data):
    """ESS week file -> the same shape without anything private (titles, descriptions, tickets)."""
    out = {k: data[k] for k in KEEP if k in data}
    out["rows"] = [{
        "date": r["date"], "project": r["project"], "title": "", "description": "", "area": "",
        "type": r["type"], "hours": r["hours"], "ticket": "",
        "category": category(r.get("title", ""), r["type"]),      # generic label, e.g. "other testing"
    } for r in data.get("rows", [])]
    return out


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def my_slices(cfg, weeks_back, only_person=None, today=None):
    """{(week, person): sanitized} from the ESS files on THIS computer, recent weeks only."""
    folder = Path(cfg.get("ess", {}).get("folder", "ess"))
    today = today or datetime.now(timezone(timedelta(hours=cfg.get("timezone_offset_hours", 8)))).date()
    oldest = (today - timedelta(days=today.weekday())) - timedelta(weeks=weeks_back)
    out = {}
    for wk in sorted(folder.glob("????-??-??")):
        try:
            if datetime.strptime(wk.name, "%Y-%m-%d").date() < oldest:
                continue
        except ValueError:
            continue
        for pk in cfg["people"]:
            f = wk / f"{pk}.json"
            if f.exists() and (only_person in (None, pk)):
                out[(wk.name, pk)] = sanitize(json.loads(f.read_text(encoding="utf-8")))
    return out


def github_slices(cfg, week_start, warn):
    """{person: {"sections": [...]}} for one week, counts only. Empty if there is no token."""
    token = os.environ.get("GITHUB_TOKEN") or _gh_cli_token()
    if not token or "github" not in cfg.get("sources", ["github", "ess"]):
        return {}
    os.environ["GITHUB_TOKEN"] = token
    from .sources import github as gh
    window = week_window(week_start, cfg.get("timezone_offset_hours", 8))
    out = {}
    for pk, sections in gh.collect(cfg, window, warn).items():
        out[pk] = {"week_start": week_start, "person": pk,
                   "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "sections": [{"title": s.title, "metrics": s.metrics, "daily": s.daily, "note": ""} for s in sections if s.has_activity()]}
    return out


def _gh_cli_token():
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def build_page_data(cfg, slice_dir):
    """data for site/data.js from every person's slice files in slice_dir/<monday>/."""
    cfg = copy.deepcopy(cfg)
    cfg.setdefault("ess", {})["folder"] = str(slice_dir)
    tz = cfg.get("timezone_offset_hours", 8)
    with tempfile.TemporaryDirectory() as tmp:
        for wk in sorted(p.name for p in Path(slice_dir).glob("????-??-??") if p.is_dir()):
            window = week_window(wk, tz)
            data = ess_source.collect(cfg, window, lambda w: None)
            for pk in cfg["people"]:
                g = Path(slice_dir) / wk / f"github-{pk}.json"
                if g.exists():
                    for s in json.loads(g.read_text(encoding="utf-8")).get("sections", []):
                        data[pk].append(Section(source="github", title=s["title"], metrics=s["metrics"], daily=s.get("daily", {})))
            write_json(Path(tmp) / f"{wk}.json", to_json(cfg, window, data, []))
        return build(cfg, tmp, bool(cfg.get("site", {}).get("include_details", False)))


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r


def write_site(cfg, repo, slices, github, page_source=None):
    """Write slice files into repo/slices and rebuild repo/data.js from every slice there."""
    repo = Path(repo)
    sdir = repo / "slices"
    for (wk, pk), data in slices.items():
        write_json(sdir / wk / f"{pk}.json", data)
    for (wk, pk), data in github.items():
        write_json(sdir / wk / f"github-{pk}.json", data)
    page = build_page_data(cfg, sdir)
    (repo / "data.js").write_text("window.QA_DATA = " + json.dumps(page, ensure_ascii=False) + ";\n", encoding="utf-8")
    if page_source and Path(page_source).exists():
        shutil.copyfile(page_source, repo / "index.html")


def publish(cfg, repo, slices, github, who, page_source=None, log=print):
    repo = Path(repo).expanduser()
    if not (repo / ".git").exists():
        raise SystemExit(f"The site repo is not cloned at {repo}.\nRun:  git clone https://github.com/DanDanica/qa-weekly-report \"{repo}\"")
    for attempt in range(1, 4):
        git(repo, "fetch", "-q", "origin")
        git(repo, "reset", "-q", "--hard", "origin/main")
        write_site(cfg, repo, slices, github, page_source)
        git(repo, "add", "-A")
        if git(repo, "diff", "--cached", "--quiet", check=False).returncode == 0:
            log("Site already up to date.")
            return False
        git(repo, "commit", "-q", "-m", f"Update QA numbers ({who})")
        if git(repo, "push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
            log("Published: https://dandanica.github.io/qa-weekly-report/ (live in about a minute)")
            return True
        log(f"Push was refused (someone else published just now); retrying ({attempt}/3)")
    raise RuntimeError("could not publish after 3 tries")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_report.team_publish")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--person", help="Your key in config.json (people). Default: every person with an ESS file here.")
    ap.add_argument("--fetch", action="store_true", help="Read my ESS entries first (needs Playwright and my .env).")
    ap.add_argument("--env-dir", default=".", help="Folder with my .env (with --fetch).")
    ap.add_argument("--week-start", help="A Monday. Default: this week.")
    ap.add_argument("--repo", help="The site repo clone. Default: config.json site.repo_dir or ~/qa-weekly-site.")
    ap.add_argument("--weeks-back", type=int, default=3, help="How many earlier weeks of my ESS files to include.")
    args = ap.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    tz = cfg.get("timezone_offset_hours", 8)
    try:
        window = week_window(args.week_start, tz)
    except ValueError as e:
        sys.exit(str(e))
    week = f"{window.start:%Y-%m-%d}"
    if args.person and args.person not in cfg["people"]:
        sys.exit(f"Unknown person '{args.person}'. Known: {', '.join(cfg['people'])}")

    if args.fetch:
        if not args.person:
            sys.exit("--fetch needs --person")
        from .ess_fetch import fetch_person
        try:
            n, hours, days, path = fetch_person(cfg, args.person, Path(args.env_dir).expanduser().resolve(), window)
        except (RuntimeError, SystemExit) as e:
            sys.exit(f"Could not read ESS: {e}")
        print(f"{args.person}: read {n} ESS rows ({hours:g} h over {days} days)")

    warnings = []
    slices = my_slices(cfg, args.weeks_back, args.person)
    if not slices:
        sys.exit("No ESS files found on this computer yet (ess/<monday>/<person>.json).")
    github = {(week, pk): d for pk, d in github_slices(cfg, week, warnings.append).items()}
    if not github:
        print("No GitHub token here: GitHub numbers stay as they were.")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)

    repo = args.repo or cfg.get("site", {}).get("repo_dir", "~/qa-weekly-site")
    page = Path("site/index.html")
    publish(cfg, repo, slices, github, args.person or "team", page_source=page if page.exists() else None)


if __name__ == "__main__":
    main()
