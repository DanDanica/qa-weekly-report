"""GitHub activity for each QA, grouped by project. Counts only, no AI.

Needs a token that can read every repo listed in config.json
(see README: a read-only fine-grained personal access token).
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode

from ..models import Item, Section

API = "https://api.github.com"
MAX_ITEMS_PER_QUERY = 100      # GitHub search returns at most 100 per page; we warn when there are more
SEARCH_PAUSE_SECONDS = 2.2     # GitHub allows 30 searches per minute


class GitHubError(Exception):
    pass


class Client:
    def __init__(self, token, sleep=time.sleep):
        self.token = token
        self.sleep = sleep

    def _get(self, path, params=None):
        url = API + path + ("?" + urlencode(params) if params else "")
        for attempt in range(4):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "qa-weekly-report",
            })
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (403, 429) and attempt < 3:
                    wait = int(e.headers.get("Retry-After") or 0)
                    if not wait and e.headers.get("X-RateLimit-Remaining") == "0":
                        wait = max(1, int(e.headers.get("X-RateLimit-Reset", "0")) - int(time.time())) + 1
                    wait = wait or 30 * (attempt + 1)
                    if wait > 300:
                        raise GitHubError("rate limit reached; try again later") from None
                    self.sleep(wait)
                    continue
                raise GitHubError(f"HTTP {e.code} for {path}") from None
            except urllib.error.URLError as e:
                raise GitHubError(f"network error for {path}: {e.reason}") from None
        raise GitHubError(f"gave up on {path}")

    def pages(self, path, params=None, max_pages=20):
        out = []
        for page in range(1, max_pages + 1):
            chunk = self._get(path, {**(params or {}), "per_page": 100, "page": page})
            out.extend(chunk)
            if len(chunk) < 100:
                break
        return out

    def search(self, q):
        self.sleep(SEARCH_PAUSE_SECONDS)
        data = self._get("/search/issues", {"q": q, "per_page": MAX_ITEMS_PER_QUERY})
        return data.get("items", []), data.get("total_count", 0)


def _utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _in_range(stamp, start, end):
    return start <= stamp < end        # ISO UTC strings compare correctly as text


def _day(stamp, tz):
    """'2026-12-01T03:20:00Z' -> '2026-12-01' in the reporting timezone (None if missing)."""
    if not stamp:
        return None
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d")


def _label_names(issue):
    return {l["name"].lower() for l in issue.get("labels", [])}


def _issue_item(repo, issue):
    return Item(f"{repo}#{issue['number']} {issue['title']}", issue.get("html_url"))


def _repo_of(issue):
    return issue["repository_url"].rsplit("/repos/", 1)[-1]


def _is_placeholder(value):
    return "replace" in value.lower()


def collect(cfg, window, warn, client=None):
    """GitHub numbers per person and project.

    Bugs opened   = issues the person created this week that carry a bug label.
    Bugs verified = bug issues closed this week BY the person (that is how a bug
                    fix gets confirmed), plus any issue with a "verified" label.
    One search covers all of a project's repos at once (GitHub treats repeated
    repo: terms as OR), which keeps us well inside the search rate limit.
    """
    gh = cfg.get("github", {})
    client = client or Client(os.environ.get("GITHUB_TOKEN", ""))
    start, end = _utc(window.start), _utc(window.end)
    rng = f"{start}..{end}"
    bug_labels = {x.lower() for x in gh.get("bug_labels", ["bug"])}
    verified_labels = {x.lower() for x in gh.get("verified_labels", [])}
    people = cfg["people"]

    comment_cache = {}

    def comments_for(repo):
        """All comments in the window for one repo, bucketed by author login."""
        if repo not in comment_cache:
            buckets = {}
            for path, link_field in ((f"/repos/{repo}/issues/comments", "issue_url"),
                                     (f"/repos/{repo}/pulls/comments", "pull_request_url")):
                for c in client.pages(path, {"since": start}):
                    if not _in_range(c["created_at"], start, end):
                        continue
                    login = (c.get("user") or {}).get("login", "").lower()
                    number = c.get(link_field, "").rstrip("/").rsplit("/", 1)[-1]
                    buckets.setdefault(login, []).append(Item(f"Comment on {repo}#{number}", c.get("html_url")))
            comment_cache[repo] = buckets
        return comment_cache[repo]

    result = {pk: [] for pk in people}
    for project, pcfg in cfg["projects"].items():
        repos = [r for r in pcfg["repos"] if not _is_placeholder(r)]
        if not repos:
            continue
        scope = " ".join(f"repo:{r}" for r in repos)
        for pk, person in people.items():
            user = person["github"].lower()
            if _is_placeholder(user):
                continue                                   # that person's GitHub username isn't set yet
            m = {k: 0 for k in (
                "Issues opened", "Bugs opened", "Issues closed (involved)", "Bugs verified",
                "PRs opened", "PRs merged", "PR reviews", "Comments", "Commits")}
            opened, closed, prs, reviewed, commits, comments = [], [], [], [], [], []
            notes = []
            daily = {}

            def bump(day, key):
                if day:
                    daily.setdefault(day, {}).setdefault(key, 0)
                    daily[day][key] += 1

            try:
                items, total = client.search(f"{scope} is:issue author:{user} created:{rng}")
                if total > len(items):
                    warn(f"{project}: {user} opened {total} issues; only the first {len(items)} are counted")
                for i in items:
                    m["Issues opened"] += 1
                    opened.append(_issue_item(_repo_of(i), i))
                    if _label_names(i) & bug_labels:
                        m["Bugs opened"] += 1
                        bump(_day(i.get("created_at"), window.start.tzinfo), "Bugs opened")
                    else:
                        bump(_day(i.get("created_at"), window.start.tzinfo), "Other tickets")

                items, total = client.search(f"{scope} is:issue involves:{user} closed:{rng}")
                if total > len(items):
                    warn(f"{project}: {total} closed issues involve {user}; only the first {len(items)} are counted")
                for i in items:
                    m["Issues closed (involved)"] += 1
                    closed.append(_issue_item(_repo_of(i), i))
                    labels = _label_names(i)
                    verified = bool(labels & verified_labels)
                    if not verified and labels & bug_labels:
                        full = client._get(f"/repos/{_repo_of(i)}/issues/{i['number']}")
                        verified = ((full.get("closed_by") or {}).get("login", "").lower() == user)
                    if verified:
                        m["Bugs verified"] += 1
                        bump(_day(i.get("closed_at"), window.start.tzinfo), "Bugs verified")

                items, _ = client.search(f"{scope} is:pr author:{user} created:{rng}")
                for i in items:
                    m["PRs opened"] += 1
                    prs.append(_issue_item(_repo_of(i), i))
                items, _ = client.search(f"{scope} is:pr author:{user} is:merged merged:{rng}")
                m["PRs merged"] += len(items)

                items, _ = client.search(f"{scope} is:pr reviewed-by:{user} updated:{rng}")
                for i in items[:50]:
                    repo = _repo_of(i)
                    revs = client._get(f"/repos/{repo}/pulls/{i['number']}/reviews", {"per_page": 100})
                    mine = [r for r in revs
                            if (r.get("user") or {}).get("login", "").lower() == user
                            and r.get("submitted_at") and _in_range(r["submitted_at"], start, end)]
                    if mine:
                        m["PR reviews"] += len(mine)
                        reviewed.append(_issue_item(repo, i))

                for repo in repos:
                    cs = comments_for(repo).get(user, [])
                    m["Comments"] += len(cs)
                    comments.extend(cs)
                    cm = client.pages(f"/repos/{repo}/commits", {"author": user, "since": start, "until": end}, max_pages=5)
                    m["Commits"] += len(cm)
                    for c in cm:
                        commits.append(Item(f"{repo} {c['commit']['message'].splitlines()[0]}", c.get("html_url")))
            except GitHubError as e:
                notes.append(f"GitHub could not be read for this project ({e}). Check the token's access.")
                warn(f"{project}: {e}")

            sec = Section(source="github", title=project, metrics=m, note=" ".join(notes), daily=daily)
            sec.items = _grouped([("Issues opened", opened), ("Issues closed", closed), ("PRs opened", prs),
                                  ("PRs reviewed", reviewed), ("Commits", commits), ("Comments", comments)])
            if sec.has_activity() or sec.note:
                result[pk].append(sec)
    return result


def _grouped(groups, cap=15):
    out = []
    for name, items in groups:
        if not items:
            continue
        out.append(Item(f"{name} ({len(items)})", heading=True))
        out.extend(items[:cap])
        if len(items) > cap:
            out.append(Item(f"... and {len(items) - cap} more"))
    return out
