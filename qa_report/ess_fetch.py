"""Read one week of your daily ESS entries and save them for the weekly report.

READ-ONLY: it logs in, opens the month's input sheet and reads what is already
there. It never adds, edits or deletes anything in ESS.

Run it with the Python that has Playwright installed (your work-report one):

  /Users/otis-qa/work-report/.venv/bin/python -m qa_report.ess_fetch
  /Users/otis-qa/work-report/.venv/bin/python -m qa_report.ess_fetch --week-start 2026-11-23

Credentials come from the env file named by "ess.env_dir" in config.json
(.env or .env.rtf with ESS_BASE_URL, ESS_EMAIL, ESS_PASSWORD). They are only
sent to the ESS login page and are never printed or saved.

Output: ess/<monday>/<person>.json
"""
import argparse
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .window import week_window

HEADING = re.compile(r"(\d{4}-\d{2}-\d{2})\s*\((\w+)\)\s*Total:\s*([\d.]+)")

READ_ROWS_JS = """rs => rs.map(r => {
  let day = null, n = r;
  while (n && !day) {
    let h = n.previousElementSibling;
    while (h && !day) {
      const t = h.matches && h.matches('h3') ? h : (h.querySelector ? h.querySelector('h3') : null);
      if (t) day = t.innerText.replace(/\\s+/g, ' ').trim();
      h = h.previousElementSibling;
    }
    n = n.parentElement;
  }
  const fields = {};
  r.querySelectorAll('input,select,textarea').forEach(e => {
    let key = '';
    for (const a of e.attributes) if (a.name.startsWith('wire:model')) key = a.value;
    if (!key) key = e.getAttribute('placeholder') || e.id || e.name || e.type;
    fields[key] = e.tagName === 'SELECT' ? (e.selectedOptions[0] ? e.selectedOptions[0].text : '') : e.value;
  });
  return {day, fields};
})"""


def load_env(env_dir):
    """Read ESS_* settings from .env or .env.rtf without printing them."""
    plain, rtf = env_dir / ".env", env_dir / ".env.rtf"
    if plain.exists():
        text = plain.read_text()
    elif rtf.exists():
        text = subprocess.run(["textutil", "-convert", "txt", "-stdout", str(rtf)],
                              capture_output=True, text=True, check=True).stdout
    else:
        raise SystemExit(f"No .env or .env.rtf in {env_dir}")
    cfg = {}
    for line in text.splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if m:
            cfg[m.group(1)] = m.group(2).strip("'\"")
    for k in ("ESS_BASE_URL", "ESS_EMAIL", "ESS_PASSWORD"):
        if not cfg.get(k):
            raise SystemExit(f"{k} is missing in the env file")
    cfg["ESS_BASE_URL"] = re.sub(r"/login/?$", "", cfg["ESS_BASE_URL"].rstrip("/"))
    return cfg


def parse_rows(raw_rows, first_day, last_day):
    """Turn what the page showed into plain rows, keeping only days inside the week."""
    rows, totals = [], {}
    for r in raw_rows:
        m = HEADING.search(r.get("day") or "")
        if not m:
            continue
        day = m.group(1)
        if not (first_day <= day <= last_day):
            continue
        totals[day] = float(m.group(3))
        f = r["fields"]
        rows.append({
            "date": day,
            "project": (f.get("projectSearch") or "").strip(),
            "title": (f.get("form.title") or "").strip(),
            "description": (f.get("form.description") or "").strip(),
            "area": (f.get("form.work_area_id") or "").strip(),
            "type": (f.get("form.work_type_id") or "").strip(),
            "hours": float(f.get("form.rendered_hours") or 0),
            "ticket": (f.get("form.ticket_no") or "").strip(),
        })
    return rows, totals


def fetch(env, months):
    from playwright.sync_api import sync_playwright
    base = env["ESS_BASE_URL"]
    raw = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1200})
        page.set_default_timeout(20000)
        page.goto(base + "/login")
        page.fill("#email", env["ESS_EMAIL"])
        page.fill("#password", env["ESS_PASSWORD"])
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        if "/login" in page.url:
            browser.close()
            raise RuntimeError("ESS login failed. Check the email and password in that account's env file.")
        for ym in months:
            page.goto(f"{base}/input-sheet/{ym}")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            raw += page.eval_on_selector_all("tr[data-work-hour-row-id]", READ_ROWS_JS)
        browser.close()
    return raw


def accounts(cfg):
    """{person_key: env_dir} for every ESS account in config.json."""
    e = cfg.get("ess", {})
    if e.get("accounts"):
        return {k: Path(v["env_dir"]).expanduser() for k, v in e["accounts"].items()}
    if e.get("person"):
        return {e["person"]: Path(e.get("env_dir", "~/Documents/ESS")).expanduser()}
    raise SystemExit('Add "accounts" to the "ess" section of config.json.')


def fetch_person(cfg, person, env_dir, window):
    return fetch_person_env(cfg, person, load_env(env_dir), window)


def fetch_person_env(cfg, person, env, window):
    """Same as fetch_person, with the login already in a dict (ESS_BASE_URL, ESS_EMAIL, ESS_PASSWORD)."""
    env = dict(env, ESS_BASE_URL=re.sub(r"/login/?$", "", env["ESS_BASE_URL"].rstrip("/")))
    first, last = f"{window.start:%Y-%m-%d}", f"{window.last_day:%Y-%m-%d}"
    friday = f"{window.friday:%Y-%m-%d}"
    rows, totals = parse_rows(fetch(env, sorted({first[:7], last[:7]})), first, last)
    out = Path(cfg.get("ess", {}).get("folder", "ess")) / first
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{person}.json"
    path.write_text(json.dumps({
        "week_start": first, "week_end": friday, "through": last, "person": person,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "day_totals": totals, "rows": rows,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows), sum(totals.values()), len(totals), path


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qa_report.ess_fetch")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--week-start", help="Monday, YYYY-MM-DD. Default: the current week.")
    ap.add_argument("--person", help="Only this person key. Default: every account in config.json.")
    args = ap.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    accts = accounts(cfg)
    if args.person:
        if args.person not in accts:
            raise SystemExit("Unknown person. Accounts: " + ", ".join(accts))
        accts = {args.person: accts[args.person]}
    window = week_window(args.week_start, cfg.get("timezone_offset_hours", 8))

    failed = []
    for person, env_dir in accts.items():
        try:
            n, hours, days, path = fetch_person(cfg, person, env_dir, window)
            print(f"{person}: read {n} ESS rows ({hours:g} h over {days} days) -> {path}")
        except (RuntimeError, SystemExit) as e:        # one person failing must not stop the others
            failed.append(person)
            print(f"{person}: FAILED - {e}")
    if failed:
        raise SystemExit(f"ESS fetch failed for: {', '.join(failed)}")


if __name__ == "__main__":
    main()
