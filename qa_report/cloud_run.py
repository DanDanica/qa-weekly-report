"""The automatic run, meant for GitHub Actions (nobody triggers it).

Reads each person's ESS with logins taken from environment variables:
  ESS_BASE_URL, ESS_EMAIL_<KEY>, ESS_PASSWORD_<KEY>      (KEY = person key in upper case, e.g. DANICA)
GitHub numbers use GITHUB_TOKEN if set. It then rebuilds slices/ and data.js in the
current folder (the checked-out site repo). The workflow commits and publishes.

A person with no ESS_EMAIL_<KEY> is skipped (their last numbers stay on the site).
If any login fails the run ends with an error, so GitHub emails the repo owner.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from .ess_fetch import fetch_person_env
from .team_publish import github_slices, my_slices, write_site
from .window import week_window


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_report.cloud_run")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--week-start", help="A Monday. Default: this week.")
    ap.add_argument("--repo", default=".")
    args = ap.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    cfg.setdefault("ess", {})["folder"] = "ess"
    window = week_window(args.week_start, cfg.get("timezone_offset_hours", 8))
    week = f"{window.start:%Y-%m-%d}"
    base = os.environ.get("ESS_BASE_URL", "")

    failed, done = [], []
    for pk in cfg["people"]:
        email, pw = os.environ.get(f"ESS_EMAIL_{pk.upper()}", ""), os.environ.get(f"ESS_PASSWORD_{pk.upper()}", "")
        if not (base and email and pw) or "replace" in (email + pw).lower():      # empty or still a placeholder
            print(f"{pk}: no ESS login set up here, skipped")
            continue
        try:
            n, hours, days, _ = fetch_person_env(cfg, pk, {"ESS_BASE_URL": base, "ESS_EMAIL": email, "ESS_PASSWORD": pw}, window)
            print(f"{pk}: read {n} ESS rows ({hours:g} h over {days} days)")
            done.append(pk)
        except Exception as e:                        # one person failing must not stop the others
            failed.append(pk)
            print(f"{pk}: FAILED - {type(e).__name__}: {str(e).splitlines()[0][:200]}")

    warnings = []
    github = {(week, pk): d for pk, d in github_slices(cfg, week, warnings.append).items()}
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    slices = my_slices(cfg, 12)      # whatever this run read (the ess/ folder here is fresh)
    write_site(cfg, args.repo, slices, github)
    print(f"Rebuilt data.js ({len(slices)} slice file(s), GitHub numbers for {len(github)} person(s)).")
    if failed:
        raise SystemExit(f"ESS read failed for: {', '.join(failed)}")


if __name__ == "__main__":
    main()
