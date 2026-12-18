"""Agents Control Room: one window showing the three Instagram agents.

For each page: is it healthy, what it posted today, what failed, what is coming up, and when its token runs out.
Everything is read from GitHub (run history, state/posted.json, config.yaml) plus the FPL and ESPN fixtures
for the schedules. Read-only: it never posts or changes anything.

Run:    python dashboard.py
Build:  build.cmd   (makes "Agents Dashboard.exe" on the Desktop)
Online: python dashboard.py --export site   (what the GitHub workflow runs every 10 minutes for the phone link)
Report: python dashboard.py --telegram      (sends the status report on Telegram now; without the bot's details it only prints it)
Clock:  python dashboard.py --watch 345 --rebuild   (the Watch workflow here: starts the rebuild of the phone link every 10 minutes)
        python dashboard.py --watch 345 --reports   (the "Dashboard report" workflow in the fantasyguru repo, which has the
                                                     Telegram bot's details: sends the report at each time in REPORTS)
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

PORT = 8765
OWNER = "Ammarattia94"
DASH_REPO = "agents-dashboard"  # this project's own repo: the watcher starts its "Dashboard" workflow
REPORTS = {"09:00": "Morning", "14:00": "Afternoon", "21:00": "Evening"}  # Cairo time: when the Telegram report is sent
CAIRO = ZoneInfo("Africa/Cairo")
UTC = timezone.utc
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
HAKAM_LOG = Path(r"D:\Personal\Projects\Social Media\7akam elahawy\hakam-bot\cache\queue_task.log")  # moved into Social Media (Dec 2026)
TOKEN_DAYS = 60
BUILD = hashlib.md5((HERE / "dashboard.html").read_bytes()).hexdigest()[:10]  # open windows reload themselves when this changes

# To add a page, add one line here and rebuild (build.cmd) / push (the online copy).
#   kind: which reader to use. "generic" works for any repo that has .github/workflows/post.yml,
#         state/posted.json with a "posts" list, and config.yaml with brand.handle. It shows health, today's posts,
#         failures with their reason, and the token. A page gets its own reader only when its schedule should show too.
#   skin: the card design in dashboard.html ("plain" is drawn from the two accent colours).
PROJECTS = [
    {"id": "fg", "kind": "fantasyguru", "skin": "fg", "name": "Fantasy Guru", "repo": "fantasyguru", "accent": "#ffc21a", "accent2": "#ff3b4e",
     "about": "FPL: prices, injuries, captains, round-ups"},
    {"id": "pp", "kind": "akhbar", "skin": "pp", "name": "Pitch Pulse", "repo": "akhbar", "accent": "#0a0a0a", "accent2": "#ff3131",
     "about": "Match results, MVPs, today's matches"},
    {"id": "hk", "kind": "hakam", "skin": "hk", "name": "حكم القهاوي", "repo": "7akamelahawy", "accent": "#0d3528", "accent2": "#e7b54a",
     "about": "Guess-the-player reels"},
    {"id": "ta", "kind": "toon", "skin": "ta", "name": "Toon Ammar", "repo": "toonammar", "handle": "@toonammar",
     "accent": "#e4572e", "accent2": "#ffd23f", "about": "One cartoon football legend a day (Instagram + YouTube)",
     # shown while the publisher repo does not exist yet; (done, text). Update as steps get done.
     "films_ready": 1,
     "setup": [(True, "Channel art, logo, the Toon Ammar intro and outro are ready"),
               (True, "Film 1 (Garrincha) fact-checked and posted"),
               (True, "Instagram @toonammar connected (token + account ID on the PC)"),
               (True, "Repo 'toonammar': post history, covers, films; YouTube upload through the channel login"),
               (True, "YouTube sign-in: films go to the «حكاوي عمار» playlist"),
               (True, "Story engine (episode file -> film) + fact-check per story"),
               (True, "Daily post job at 18:00 Cairo (hakam repo 'Toon Ammar daily', watcher + alerts)")]},
    {"id": "yt", "kind": "youtube", "skin": "plain", "name": "YouTube · حكاوي عمار", "repo": "7akamelahawy",
     "accent": "#ff0033", "accent2": "#282828", "about": "One channel: hakam Shorts + Toon Ammar films, each in its playlist"},
]

# ---------------------------------------------------------------- fetching


def github_token() -> str:
    """The GitHub login git already has on this PC (gives fresher data and the token dates). None is fine."""
    if os.environ.get("DASH_TOKEN"):  # the online copy runs on GitHub and is handed a read-only token
        return os.environ["DASH_TOKEN"]
    try:
        out = subprocess.run(["git", "credential", "fill"], input=f"protocol=https\nhost=github.com\nusername={OWNER}\n\n",
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                             env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}).stdout
        return next((line.split("=", 1)[1] for line in out.splitlines() if line.startswith("password=")), "")
    except Exception:
        return ""


# This PC's IPv6 route to GitHub hangs for ~20 s before falling back, so ask for IPv4 addresses only.
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda host, port, family=0, *a, **k: _getaddrinfo(host, port, socket.AF_INET, *a, **k)

TOKEN = ""
_cache: dict[str, tuple[float, object]] = {}


def fetch(url: str, headers: dict | None = None, max_age: float = 0, raw: bool = False):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": "agents-dashboard", **(headers or {})})
    last: Exception | None = None
    for wait in (5, 5, 10, 25):  # short first tries: one of GitHub's addresses is sometimes unreachable from here
        try:
            with urllib.request.urlopen(req, timeout=wait) as r:
                body = r.read().decode("utf-8")
            data = body if raw else json.loads(body)
            _cache[url] = (time.time(), data)
            return data
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404, 429):
                raise
            last = exc
        except Exception as exc:  # timeouts and resets: try again
            last = exc
        time.sleep(0.5)
    if hit:
        return hit[1]  # stale is better than nothing
    raise last or RuntimeError(url)


def gh(repo: str, path: str, max_age: float = 0, raw: bool = False):
    headers = {"Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    return fetch(f"https://api.github.com/repos/{OWNER}/{repo}/{path}", headers, max_age, raw)


def repo_file(repo: str, path: str, max_age: float = 0) -> str:
    if TOKEN:
        return gh(repo, f"contents/{path}", max_age, raw=True)
    return fetch(f"https://raw.githubusercontent.com/{OWNER}/{repo}/main/{path}", None, max(max_age, 240), raw=True)


def ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def at_local(day, hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=CAIRO)


# ---------------------------------------------------------------- shared parts


def run_facts(repo: str, now: datetime, watcher: bool, labels: dict | None = None, what: str = "Post") -> dict:
    """Today's workflow runs: failures (which post, and why), what is running, whether the watcher is alive."""
    # Only the posting workflow's runs of today and yesterday: the list of all runs is ~750 KB and this PC's line to GitHub
    # often cuts such a download off half way, which left a card empty (12 Dec 2026).
    today = now.astimezone(CAIRO).date()
    post = gh(repo, f"actions/workflows/post.yml/runs?per_page=60&created=%3E%3D{today - timedelta(days=1)}")["workflow_runs"]
    if not any(r["status"] == "completed" for r in post):  # nothing finished for two days: the last one that did
        post += gh(repo, "actions/workflows/post.yml/runs?per_page=1&status=completed")["workflow_runs"]
    mine = [r for r in post if ts(r["created_at"]).astimezone(CAIRO).date() == today]
    done = [r for r in post if r["status"] == "completed"]
    failed = []
    for r in mine:
        if r["conclusion"] != "failure":
            continue
        try:
            d = failure_details(repo, r["id"], labels or {}, what)
        except Exception:
            d = {"what": what, "why": "", "raw": "", "step": ""}
        later_ok = any(x["conclusion"] == "success" and x["created_at"] > r["created_at"] for x in post)
        failed.append({"at": r["created_at"], "text": f"{d['what']}: failed", "why": d["why"], "raw": d["raw"], "step": d["step"],
                       "recovered": later_ok, "url": r["html_url"]})
    out = {"runs_today": len(mine), "failed": failed,
           "running": any(r["status"] == "in_progress" for r in post),
           "last_failed": bool(done and done[0]["conclusion"] == "failure"),
           "last_run": done[0]["created_at"] if done else None, "warnings": []}
    if watcher:
        try:
            workflows = gh(repo, "actions/workflows?per_page=100", 120)["workflows"]
            publishing = next(w for w in workflows if w["path"] == ".github/workflows/post.yml")
            if publishing["state"] == "disabled_manually":
                out["paused"] = True
                return out
        except Exception:
            out["warnings"].append({"level": "warn", "text": "Could not verify the publishing switch"})
        w = gh(repo, "actions/workflows/watch.yml/runs?per_page=3")["workflow_runs"]
        alive = any(r["status"] != "completed" for r in w)
        recent = w and (now - ts(w[0]["updated_at"])) < timedelta(minutes=75)
        if not alive and not recent:
            out["warnings"].append({"level": "warn", "text": "The watcher is not running; posts depend on GitHub's slow schedule"})
    return out


# What a log line means, in plain words. First match wins; {0} is the first group of the pattern.
PLAIN = [
    (r"Unable to locate package|Failed to install browsers|has no installation candidate",
     "GitHub's build machine could not install the browser that draws the images. A fault on GitHub's side, not in the post."),
    (r"transfermarkt\S* -> (\d+)", "Transfermarkt refused the request coming from GitHub (it answered {0}), so the reel could not be built."),
    (r"OAuthException|Error validating access token|\"code\": ?190\b", "Instagram refused the token: it has expired or was withdrawn. A new token is needed."),
    (r"Application request limit|rate limit|\(#4\)|\"code\": ?(?:4|17|32)\b", "Instagram's hourly limit was reached."),
    (r"media.{0,40}not (?:ready|available)|\"code\": ?9007\b", "Instagram had not finished processing the media in time."),
    (r"ConnectTimeout|ReadTimeout|ConnectError|timed out|Temporary failure in name resolution", "A connection timed out."),
    (r"HTTP/\S+ 5\d\d|Server Error|Bad Gateway|Service Unavailable", "The other side answered with a server error."),
    (r"failed to push|could not save state|\[rejected\]", "The bot could not save its notes back to GitHub."),
    (r"ModuleNotFoundError|ImportError|SyntaxError|NameError|TypeError|KeyError|AttributeError", "An error in the bot's own code."),
]
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_cache_fail: dict[tuple, dict] = {}


def failure_details(repo: str, run_id: int, labels: dict, what: str) -> dict:
    """Which post a failed run was building, the step it stopped at, and the reason in plain words."""
    if (repo, run_id) in _cache_fail:
        return _cache_fail[(repo, run_id)]
    jobs = gh(repo, f"actions/runs/{run_id}/jobs")["jobs"]
    bad = next((j for j in jobs if j["conclusion"] == "failure" and j["name"] != "alert"), None)
    step = next((st["name"] for st in (bad or {}).get("steps", []) if st["conclusion"] == "failure"), "")
    out = {"what": what, "step": step, "raw": "", "why": f"Stopped at the step “{step}”." if step else ""}
    complete = True
    try:  # which post: the check job prints "due: <kind>" or sets kind=/slot=
        check = next((j for j in jobs if j["name"] == "check" and j["conclusion"] == "success"), None)
        if check and labels:
            for line in job_log(repo, check["id"]).splitlines():
                m = re.match(r"(?:due: |kind=|slot=)([a-z_]+)", line[29:])
                if m and m.group(1) in labels:
                    out["what"] = labels[m.group(1)]
                    break
    except Exception:
        complete = False
    try:  # why: the lines just before the first error mark of the failed job
        lines = [_ANSI.sub("", l[29:]) for l in job_log(repo, bad["id"]).splitlines()] if bad else []
        stop = next((i for i, l in enumerate(lines) if l.startswith("##[error]")), None)
        if stop is not None:
            block = [l for l in lines[max(0, stop - 40):stop] if l.strip() and not l.startswith(("##[", "  ")) and not re.match(r"[a-z_]+=\S*$", l)]
            marked = lines[stop][9:].strip()
            said = [l for l in block if re.search(r"(?i)\b(error|failed|fatal|exception|refused|denied)\b|^E: ", l)]
            raw = marked if not marked.startswith("Process completed") else (said[-1] if said else (block[-1] if block else ""))
            if any(l.startswith("Traceback") for l in block):
                raw = block[-1]
            out["raw"] = raw.strip()[:300]
            text = "\n".join(block + [marked])
            for pattern, plain in PLAIN:
                m = re.search(pattern, text, re.I)
                if m:
                    out["why"] = plain.format(*m.groups())
                    break
            else:
                out["why"] = out["raw"] or out["why"]
        elif bad:
            complete = False
    except Exception:
        complete = False
    if complete:
        _cache_fail[(repo, run_id)] = out
    return out


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def job_log(repo: str, job_id: int) -> str:
    """A job's log. GitHub answers with a redirect to a storage link that must be opened without our login."""
    key = f"joblog:{repo}:{job_id}"
    if key in _cache:
        return _cache[key][1]
    req = urllib.request.Request(f"https://api.github.com/repos/{OWNER}/{repo}/actions/jobs/{job_id}/logs",
                                 headers={"User-Agent": "agents-dashboard", **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {})})
    last: Exception | None = None
    for wait in (6, 8, 15):
        try:
            urllib.request.build_opener(_NoRedirect).open(req, timeout=wait)
            return ""
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 307) and exc.headers.get("Location"):
                text = fetch(exc.headers["Location"], raw=True)
                _cache[key] = (time.time(), text)
                return text
            raise
        except Exception as exc:
            last = exc
    raise last


def token_check(repo: str) -> dict:
    """What the repo's own "Instagram token check" workflow found the last time it ran."""
    runs = gh(repo, "actions/workflows/token.yml/runs?per_page=5", max_age=600).get("workflow_runs", [])
    done = [r for r in runs if r["status"] == "completed"]
    out = {"running": any(r["status"] != "completed" for r in runs), "ran": None, "ok": None, "kind": "", "days": None}
    if not done:
        return out
    run = done[0]
    out.update(ran=run["created_at"], ok=run["conclusion"] == "success")
    key = f"log:{repo}:{run['id']}"
    if key not in _cache:
        jobs = gh(repo, f"actions/runs/{run['id']}/jobs").get("jobs", [])
        _cache[key] = (time.time(), job_log(repo, jobs[0]["id"]) if jobs else "")
    for line in _cache[key][1].splitlines():
        text = line[29:]
        if text.startswith("Token refreshed"):
            out["kind"], out["days"] = "ig", int("".join(c for c in text.split("another")[1] if c.isdigit()) or 0)
        elif "no refresh needed" in text or "nothing to refresh" in text:
            out["kind"] = out["kind"] or "fb"
        elif text.startswith("##[warning]GH_PAT") or "GH_PAT secret not set" in text and "echo" not in text:
            out["kind"] = out["kind"] or "ig"
    return out


def save_secret(repo: str, name: str, value: str) -> None:
    import base64
    from nacl import encoding, public
    key = gh(repo, "actions/secrets/public-key")
    sealed = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder())).encrypt(value.encode())
    body = json.dumps({"encrypted_value": base64.b64encode(sealed).decode(), "key_id": key["key_id"]}).encode()
    req = urllib.request.Request(f"https://api.github.com/repos/{OWNER}/{repo}/actions/secrets/{name}", data=body, method="PUT",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "User-Agent": "agents-dashboard"})
    urllib.request.urlopen(req, timeout=20).close()


def start_workflow(repo: str, workflow: str, inputs: dict | None = None) -> None:
    req = urllib.request.Request(f"https://api.github.com/repos/{OWNER}/{repo}/actions/workflows/{workflow}/dispatches",
                                 data=json.dumps({"ref": "main", **({"inputs": inputs} if inputs else {})}).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "User-Agent": "agents-dashboard"})
    urllib.request.urlopen(req, timeout=20).close()


def start_token_check(repo: str) -> None:
    start_workflow(repo, "token.yml")
    _cache.pop(f"https://api.github.com/repos/{OWNER}/{repo}/actions/workflows/token.yml/runs?per_page=5", None)


# "Wake up": what each page's own watcher would start. The posting run only posts what its schedule says is due.
WAKE_POST = {"fg": {"kind": "auto", "dry_run": "false"},
             "pp": {"slot": "auto", "dry_run": "false", "force": "false"},
             "hk": {"dry_run": "false", "force": "false", "player": "", "attempt": "1"}}


def wake(pid: str, repo: str) -> dict:
    """Start the page's watcher (it then queues its own replacement) and one check-and-post run right now."""
    runs = lambda wf: gh(repo, f"actions/workflows/{wf}/runs?per_page=10", max_age=0).get("workflow_runs", [])  # noqa: E731
    watching = any(r["status"] == "in_progress" for r in runs("watch.yml"))
    queued = any(r["status"] in ("queued", "pending", "waiting") for r in runs("watch.yml"))
    if not (watching and queued):
        start_workflow(repo, "watch.yml")
    posting = any(r["status"] != "completed" for r in runs("post.yml"))
    if not posting:
        start_workflow(repo, "post.yml", WAKE_POST[pid])
    parts = ["the watcher was already on duty" if watching and queued else "the watcher is starting",
             "a post is already being made" if posting else "it is checking now and will post whatever is due"]
    return {"ok": True, "text": f"Woken up: {parts[0]}, and {parts[1]}. Nothing that isn't due gets posted."}


def action(do: str, pid: str) -> dict:
    """Buttons on a card. "renew": check (and, when auto-renew is on, renew) the token now. "auto": turn auto-renew on."""
    repo = next((p["repo"] for p in PROJECTS if p["id"] == pid), None)
    if not repo or not TOKEN:
        return {"ok": False, "text": "This needs the GitHub login that git uses on this PC, and none was found."}
    try:
        if do == "auto":
            save_secret(repo, "GH_PAT", TOKEN)
            _cache.pop(f"https://api.github.com/repos/{OWNER}/{repo}/actions/secrets", None)
            start_token_check(repo)
            return {"ok": True, "text": "Auto-renew is on. A token check is running now; the card updates in about a minute."}
        if do == "wake":
            return wake(pid, repo)
        if do == "renew":
            start_token_check(repo)
            return {"ok": True, "text": "Token check started. The card updates in about a minute."}
    except Exception as exc:
        return {"ok": False, "text": f"GitHub refused: {type(exc).__name__}: {exc}"}
    return {"ok": False, "text": "Unknown action"}


def token_facts(repo: str, now: datetime, never_note: str = "") -> dict | None:
    if not TOKEN:
        return None
    try:
        secrets = {s["name"]: s for s in gh(repo, "actions/secrets", max_age=1800).get("secrets", [])}
    except Exception:
        return None
    ig = secrets.get("IG_ACCESS_TOKEN")
    if not ig:
        return {"missing": True}
    saved = ts(ig["updated_at"])
    expires = saved + timedelta(days=TOKEN_DAYS)
    try:
        check = token_check(repo)
    except Exception:
        check = {"running": False, "ran": None, "ok": None, "kind": "", "days": None}
    if check["days"] and ts(check["ran"]) >= saved - timedelta(minutes=10):
        expires = ts(check["ran"]) + timedelta(days=check["days"])
    auto = "GH_PAT" in secrets
    if check["running"]:
        status = "checking the token now…"
    elif check["ok"] is False:
        status = "the last token check FAILED"
    elif check["kind"] == "fb":
        status = "Facebook-login token: no 60-day renewal needed. Checked every week; Telegram alerts if it stops"
    elif check["ok"]:
        status = "works" + (", renews itself every week" if auto else "")
    else:
        status = "not checked yet"
    return {"saved": iso(saved), "expires": iso(expires), "days_left": (expires - now).days, "auto": auto, "kind": check["kind"],
            "no_expiry": check["kind"] == "fb" and bool(check["ok"]), "checked": check["ran"],
            "check_failed": check["ok"] is False, "status": status, "telegram": "TELEGRAM_BOT_TOKEN" in secrets, "note": never_note}


def finish(p: dict, now: datetime, facts: dict, posted: list, upcoming: list, issues: list, warnings: list, stats: list, token: dict | None) -> dict:
    today = now.astimezone(CAIRO).date()
    posted_today = [x for x in posted if ts(x["at"]) and ts(x["at"]).astimezone(CAIRO).date() == today]
    posted_today.sort(key=lambda x: x["at"], reverse=True)
    yesterday = sum(1 for x in posted if ts(x["at"]) and ts(x["at"]).astimezone(CAIRO).date() == today - timedelta(days=1))
    upcoming = [u for u in upcoming if not (u.get("at") and u["state"] == "maybe" and ts(u["at"]) < now)]  # "if needed" and its time passed
    upcoming = sorted([u for u in upcoming if u.get("at")], key=lambda u: u["at"]) + [u for u in upcoming if not u.get("at")]
    warnings = facts["warnings"] + warnings
    if token:
        if token.get("missing"):
            warnings.append({"level": "bad", "text": "No Instagram token is saved: nothing can be posted"})
        elif token.get("check_failed"):
            warnings.append({"level": "bad", "text": "The Instagram token check failed: the token may have stopped working"})
        elif token["days_left"] <= 10 and not token.get("no_expiry"):
            warnings.append({"level": "bad" if token["days_left"] <= 3 else "warn",
                             "text": f"Instagram token runs out in about {max(token['days_left'], 0)} days"})
        if not token.get("missing") and not token.get("telegram"):
            warnings.append({"level": "warn", "text": "Telegram alerts are not set up"})
    overdue = [u for u in upcoming if u.get("at") and u["state"] == "due" and now - ts(u["at"]) > timedelta(minutes=60)]
    if facts.get("paused"):
        upcoming = []
        health = {"level": "info", "text": "Paused"}
    elif facts["last_failed"]:
        health = {"level": "bad", "text": "Last run failed"}
    elif any(w["level"] == "bad" for w in warnings):
        health = {"level": "bad", "text": "Needs attention"}
    elif overdue:
        health = {"level": "warn", "text": "A post is late"}
    elif any(w["level"] == "warn" for w in warnings):
        health = {"level": "warn", "text": "Working, with warnings"}
    else:
        health = {"level": "ok", "text": "Posting now" if facts["running"] else "All good"}
    last = max((x["at"] for x in posted), default=None)
    nxt = next((u for u in upcoming if u.get("at") and u["state"] != "maybe" and ts(u["at"]) > now), None)
    return {**p, "ig": f"https://www.instagram.com/{p['handle'].lstrip('@')}/" if p.get("handle") else "",
            "github": f"https://github.com/{OWNER}/{p['repo']}/actions", "health": health,
            "stats": [{"label": "Posted today", "value": str(len(posted_today))},
                      {"label": "Failed runs", "value": str(len(facts["failed"])), "bad": bool(facts["failed"])}, *stats],
            "last_post": last, "next": nxt, "posted": posted_today, "yesterday": yesterday, "upcoming": upcoming[:14],
            "issues": sorted(facts["failed"] + issues, key=lambda i: i.get("at") or "", reverse=True), "warnings": warnings, "token": token}


# ---------------------------------------------------------------- Fantasy Guru

FG_LABEL = {"price_changes": "Price changes", "price_watch": "Price watch", "injuries": "Injury news", "roundup": "Match round-up",
            "fixtures": "Gameweek fixtures", "buy_sell": "Buy / sell", "captain": "Captain picks", "team_of_week": "Team of the week",
            "review": "Gameweek review", "due_a_haul": "Due a haul", "suspension": "Suspension watch",
            "press": "Press room", "hot": "On fire", "differential": "Differentials", "budget": "Budget heroes", "bonus_magnets": "Bonus magnets",
            "set_pieces": "Penalty takers", "gk_picks": "Goalkeeper picks", "def_picks": "Defender picks", "mid_picks": "Midfielder picks",
            "fwd_picks": "Forward picks", "flops": "Flops of the week", "club_points": "Points by club", "price_week": "Price moves this gameweek",
            "fixture_runs": "Fixture runs", "clean_sheets": "Clean sheet watch", "dgw_alert": "Double / blank alert", "deadline": "Deadline reminder",
            "versus": "A vs B", "template_xi": "Template XI", "scout_xi": "Scout XI", "history": "Old enemies", "player_of_day": "Player of the day",
            "stat_of_day": "Stat of the day", "quiz": "Quiz Reel"}


def fantasy_guru(p: dict, now: datetime) -> dict:
    repo = p["repo"]
    cfg = yaml.safe_load(repo_file(repo, "config.yaml", 900))
    state = json.loads(repo_file(repo, "state/posted.json"))
    facts = run_facts(repo, now, watcher=True, labels=FG_LABEL)
    p = {**p, "handle": cfg["brand"]["handle"]}
    sch, done = cfg["schedule"], state.get("done", {})
    local = now.astimezone(CAIRO)
    posted = [{"at": x["at"], "title": x["summary"], "sub": FG_LABEL.get(x['kind'], x['kind']) + (f" · {x['theme']}" if x.get("theme", "").endswith("reel") else f" · {x.get('theme', '')} look"), "url": x.get("permalink", "")}
              for x in state.get("posts", [])]
    real = {(x["kind"], x["at"][:16]) for x in state.get("posts", [])}
    issues = []
    for key, when in done.items():  # keys finished today without a post = nothing worth posting
        kind = key.split(":")[0]
        if ts(when).astimezone(CAIRO).date() == local.date() and not any(k == kind and abs((ts(a + ":00Z") - ts(when)).total_seconds()) < 400 for k, a in real):
            issues.append({"at": when, "text": f"{FG_LABEL.get(kind, kind)}: nothing new to post, skipped", "info": True})

    up: list[dict] = []
    # The bot skips buying advice while a gameweek is being played (schedule.hold_while_live): from the deadline until
    # the gameweek's last match is over (taken as its last kick-off + 2 hours). Those posts are not listed then either.
    held, live = set(sch.get("hold_while_live") or []), []
    early, next_dl = sch.get("deadline_day_early") or {}, None   # on deadline day these daily posts go out N hours before it
    try:
        for e in fetch("https://fantasy.premierleague.com/api/bootstrap-static/", max_age=1500)["events"]:
            if e.get("is_next"):
                next_dl = ts(e["deadline_time"])
            if e.get("is_current") or e.get("is_next"):
                kos = [ts(x["kickoff_time"]) for x in fetch(f"https://fantasy.premierleague.com/api/fixtures/?event={e['id']}", max_age=1500)
                       if x.get("kickoff_time") and not (x.get("finished") or x.get("finished_provisional"))]
                if kos:
                    live.append((ts(e["deadline_time"]), max(kos) + timedelta(hours=2)))
    except Exception:
        pass                                    # without FPL the list simply shows them, as the schedule says

    def add(kind: str, key: str, when: datetime | None, note: str = "", maybe: bool = False, queue: bool = False):
        if key in done:
            return
        if kind in held and any(a <= (when or now) <= b for a, b in live):
            return
        if when and when > now + timedelta(hours=40):
            return
        state_ = "maybe" if maybe else ("due" if when and when <= now else "soon")
        up.append({"at": iso(when), "label": FG_LABEL.get(kind, kind.replace("_", " ").capitalize()), "note": note, "state": state_,
                   "_kind": kind, "_day": key.split(":")[-1] if key.count("-") == 2 and len(key.split(":")[-1]) == 10 else ""})

    for day in (local.date(), local.date() + timedelta(days=1)):
        add("price_changes", f"price_changes:{day}", at_local(day, sch["price_changes"]))
        add("injuries", f"injuries:{day}", at_local(day, sch["injuries"]), "only if FPL flags someone new", maybe=True)
        for kind in ("buy_sell", "price_watch"):     # daily only in the old schedule; buy / sell is now once per gameweek
            if sch.get(kind):
                add(kind, f"{kind}:{day}", at_local(day, sch[kind]))
        for kind, at in (sch.get("daily") or {}).items():
            t = at_local(day, at)
            if kind in early and next_dl and next_dl.astimezone(CAIRO).date() == day:
                t = min(t, next_dl - timedelta(hours=float(early[kind])))
            add(kind, f"{kind}:{day}", t, "only when there is fresh team news" if kind == "press" else "", maybe=kind == "press", queue=True)
        for kind, spec in (sch.get("weekly") or {}).items():
            if day.strftime("%a") == spec.split()[0]:
                add(kind, f"{kind}:{day}", at_local(day, spec.split()[1]), "weekly", queue=True)
    stats = []
    try:
        boot = fetch("https://fantasy.premierleague.com/api/bootstrap-static/", max_age=1500)
        events = boot["events"]
        nxt = next((e for e in events if e.get("is_next")), None)
        last = max((e for e in events if e.get("finished")), key=lambda e: e["id"], default=None)
        if nxt:
            gw, dl = nxt["id"], ts(nxt["deadline_time"])
            stats.append({"label": f"GW{gw} deadline", "value": dl.astimezone(CAIRO).strftime("%a %H:%M")})
            add("captain", f"captain:{gw}", dl - timedelta(hours=float(sch["captain_hours_before"])), f"GW{gw}, deadline day")
            # As the bot does: everything about the next gameweek waits until the matches of the current one are over,
            # and what would then come after the deadline is dropped.
            over = max((b for a, b in live if a <= now), default=None)
            wait = lambda t: over if over and t < over else t  # noqa: E731
            for kind, hours, after in (("fixtures", "fixtures_hours_before", "fixtures_after"), ("suspension", "suspension_hours_before", "suspension_after")):
                start = (dl - timedelta(hours=float(sch[hours]))).astimezone(CAIRO)
                gate = at_local(start.date(), sch[after])
                t = wait(max(start, gate) if start.time() < gate.time() else start)
                if t < dl:
                    add(kind, f"{kind}:{gw}", t, f"GW{gw}")
            for kind, hours in (sch.get("before_deadline") or {}).items():
                t = dl - timedelta(hours=float(hours))
                t = t if kind == "deadline" else wait(t)
                if t < dl:
                    add(kind, f"{kind}:{gw}", t, f"GW{gw}" + (", only if one is coming" if kind == "dgw_alert" else ""),
                        maybe=kind in ("dgw_alert", "history"), queue=True)
            # the advice of the week: "D-2 20:00" = two days before the deadline's day at 20:00, never in its last hours
            stop = dl - timedelta(hours=float(sch.get("gameweek_stop_hours", 6)))
            for kind, spec in (sch.get("gameweek") or {}).items():
                n, at = spec.split()
                t = wait(at_local(dl.astimezone(CAIRO).date() + timedelta(days=int(n[1:] or 0)), at))
                if t <= stop and now < stop:
                    add(kind, f"{kind}:{gw}", t, f"GW{gw}", queue=True)
            slots: dict[str, int] = {}
            for f in fetch(f"https://fantasy.premierleague.com/api/fixtures/?event={gw}", max_age=1500):
                if f.get("kickoff_time"):
                    slots[f["kickoff_time"]] = slots.get(f["kickoff_time"], 0) + 1
            for ko, n in slots.items():
                k = ts(ko)
                add("roundup", f"roundup:{ko}", k + timedelta(hours=2, minutes=5),
                    f"{n} match{'es' if n > 1 else ''}, kick-off {k.astimezone(CAIRO):%H:%M}")
        cur = next((e for e in events if e.get("is_current")), None)
        if cur and not cur.get("finished") and (not nxt or cur["id"] != nxt["id"]):
            # the gameweek being played now: a round-up after each kick-off slot (the bot posts them as matches end)
            cslots: dict[str, int] = {}
            for f in fetch(f"https://fantasy.premierleague.com/api/fixtures/?event={cur['id']}", max_age=1500):
                if f.get("kickoff_time") and not f.get("finished"):
                    cslots[f["kickoff_time"]] = cslots.get(f["kickoff_time"], 0) + 1
            for ko, n in cslots.items():
                k = ts(ko)
                add("roundup", f"roundup:{ko}", k + timedelta(hours=2, minutes=5),
                    f"GW{cur['id']} · {n} match{'es' if n > 1 else ''}, kick-off {k.astimezone(CAIRO):%H:%M}")
        if last and ts(last["deadline_time"]) >= now - timedelta(days=10) and (not nxt or nxt["id"] == last["id"] + 1):
            for kind in ("review", "team_of_week", "due_a_haul"):
                if last.get("data_checked"):
                    add(kind, f"{kind}:{last['id']}", at_local(local.date(), sch[kind]), f"GW{last['id']}")
                else:
                    add(kind, f"{kind}:{last['id']}", None, f"GW{last['id']}, after FPL confirms the scores", maybe=True)
            if last.get("data_checked"):
                for kind, at in (sch.get("after_gameweek") or {}).items():
                    add(kind, f"{kind}:{last['id']}", at_local(local.date(), at), f"GW{last['id']}", queue=True)
    except Exception as exc:
        facts["warnings"].append({"level": "warn", "text": f"Could not read FPL fixtures for the schedule ({type(exc).__name__})"})
    # Posts whose time has come go out one at a time, most important first, spaced apart and never in the quiet
    # hours. Give each one the time it should really go out, so the list reads as a plan and not as a pile.
    newest = max((x["at"] for x in posted), default=None)
    quiet = sch.get("quiet_hours") or ["00:00", "00:00"]
    in_quiet = lambda t: (lambda x, a, b: a <= x < b if a <= b else (x >= a or x < b))(t.astimezone(CAIRO).strftime("%H:%M"), quiet[0], quiet[1])  # noqa: E731
    try:
        order = re.findall(r'"(\w+)"', re.search(r"ORDER = \[(.*?)\]", repo_file(repo, "src/fantasyguru/schedule.py", 900), re.S).group(1))
    except Exception:
        order = []
    rank = lambda u: order.index(u["_kind"]) if u["_kind"] in order else len(order)  # noqa: E731
    urgent = {"roundup", "deadline", "captain"}
    line = sorted((u for u in up if u["state"] == "due" and u["_kind"] not in urgent), key=rank)
    gap = timedelta(minutes=float(sch.get("min_gap_minutes", 0) or 0))
    step = gap + timedelta(minutes=8)                      # GitHub's timer adds a few minutes to every turn
    limit = int(sch.get("max_posts_per_day", 0) or 0)
    sent = {}
    for x in posted:
        d = ts(x["at"]).astimezone(CAIRO).date()
        sent[d] = sent.get(d, 0) + 1
    slot = max(now + timedelta(minutes=5), ts(newest) + gap if newest else now)
    stale = bool(line) and not in_quiet(now) and (not newest or now - ts(newest) > timedelta(hours=3))
    for n, u in enumerate(line):
        for _ in range(400):                               # move past the quiet hours and past full days
            day = slot.astimezone(CAIRO).date()
            if in_quiet(slot):
                slot += timedelta(minutes=10)
            elif limit and sent.get(day, 0) >= limit:
                slot = at_local(day + timedelta(days=1), "00:00")
            else:
                break
        day = slot.astimezone(CAIRO).date()
        if u["_day"] and u["_day"] != day.isoformat():     # a daily post that no longer fits today is not carried over
            u.update(at=None, state="skipped", note="no room left today, back tomorrow")
            continue
        if n == 0 and stale:                               # nothing has gone out for three hours in the daytime: a real delay
            continue
        u.update(at=iso(slot), state="next" if n == 0 else "queued", note=(u["note"] + " · " if u["note"] else "") + "estimated time")
        sent[day] = sent.get(day, 0) + 1
        slot += step
    for u in up:
        u.pop("_kind", None); u.pop("_day", None)
    token = token_facts(repo, now, "Meta shows no end date for this token; 60 days is the safe assumption")
    return finish(p, now, facts, posted, up, issues, [], stats, token)


# ---------------------------------------------------------------- Pitch Pulse

LEAGUE = {"eng.1": "Premier League", "esp.1": "La Liga", "uefa.champions": "Champions League"}


def pitch_pulse(p: dict, now: datetime) -> dict:
    repo = p["repo"]
    cfg = yaml.safe_load(repo_file(repo, "config.yaml", 900))
    state = json.loads(repo_file(repo, "state/posted.json"))
    facts = run_facts(repo, now, watcher=True, labels={"matches": "Match post", "fixtures": "Today's matches", "fpl": "FPL post", "news": "News post"})
    handle = cfg["brand"]["handle"]
    p = {**p, "handle": "" if handle == "@pitchpulse" else handle}
    local = now.astimezone(CAIRO)
    posted = [{"at": x["at"], "title": x.get("summary", ""), "sub": x.get("slot", ""), "url": ""} for x in state.get("posts", [])]
    seen = {m["id"]: m for m in state.get("matches", [])}
    issues = [{"at": m.get("at"), "text": f"{m.get('title', m['id'])}: {m.get('status')}", "info": True}
              for m in state.get("matches", []) if m.get("status") not in ("posted", None) and ts(m.get("at")) and ts(m["at"]).astimezone(CAIRO).date() == local.date()]
    up: list[dict] = []
    fx_done = {f.get("date") for f in state.get("fixtures", [])}
    fpl_done = {f.get("date") for f in state.get("fpl", [])}
    for day in (local.date(), local.date() + timedelta(days=1)):
        t = at_local(day, cfg.get("fixtures", {}).get("post_after_local", "09:00"))
        if str(day) not in fx_done and t < now + timedelta(hours=40):
            up.append({"at": iso(t), "label": "Today's matches", "note": "only on a match day", "state": "maybe" if t > now else "due" if now - t < timedelta(hours=3) else "maybe"})
        h, m = cfg["fpl"]["post_after_utc"].split(":")
        t = datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=UTC)
        if cfg["fpl"].get("enabled", True) and str(day) not in fpl_done and t < now + timedelta(hours=40):
            up.append({"at": iso(t), "label": "FPL buy & sell", "note": "daily", "state": "due" if t <= now else "soon"})
    live = 0
    for day in (now.astimezone(UTC).date(), now.astimezone(UTC).date() + timedelta(days=1)):
        for lg in cfg["matches"]["leagues"]:
            try:
                board = fetch(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={day:%Y%m%d}", max_age=240)
            except Exception:
                continue
            for e in board.get("events", []):
                ko, st = ts(e["date"]), e["status"]["type"]["state"]
                if f"{lg}:{e['id']}" in seen and seen[f"{lg}:{e['id']}"].get("status") == "posted":
                    continue
                if st == "post" and now - ko > timedelta(hours=6):
                    continue
                live += st == "in"
                note = {"pre": "half-time and full-time posts", "in": "LIVE · " + e["status"]["type"].get("shortDetail", ""), "post": "full time, post is due"}[st]
                up.append({"at": iso(ko), "label": e.get("shortName", e["name"]).replace(" @ ", " v "), "note": f"{LEAGUE.get(lg, lg)} · {note}",
                           "state": "live" if st == "in" else "due" if st == "post" else "soon"})
    stats = [{"label": "Live now", "value": str(live)}]
    warnings = []
    n_today = sum(1 for x in posted if ts(x["at"]).astimezone(CAIRO).date() == local.date())
    if n_today >= 25:
        warnings.append({"level": "warn", "text": f"{n_today} posts today, each also a Story: Instagram allows 100 publishes in 24 hours"})
    if not p["handle"]:
        warnings.append({"level": "info", "text": 'The handle in config.yaml is still the placeholder "@pitchpulse"'})
    return finish(p, now, facts, posted, up, issues, warnings, stats, token_facts(repo, now))


# ---------------------------------------------------------------- حكم القهاوي


GAME_AR = {"who": "من اللاعب؟", "duel": "أغلى ولا أرخص؟", "odd": "مين الغريب؟", "club": "خمّن النادي", "tf": "صح ولا غلط؟"}


def hakam(p: dict, now: datetime) -> dict:
    repo = p["repo"]
    cfg = yaml.safe_load(repo_file(repo, "config.yaml", 900))
    state = json.loads(repo_file(repo, "state/posted.json"))
    facts = run_facts(repo, now, watcher=False, what="Reel")
    p = {**p, "handle": (cfg.get("brand") or {}).get("handle", "")}
    sch = cfg["schedule"]
    local = now.astimezone(CAIRO)
    posted = [{"at": x["at"], "title": x["name"], "sub": f"Reel · {x.get('difficulty', '')}", "url": x.get("permalink", "")}
              for x in state.get("posts", [])]
    skipped = [f for f in state.get("failed", []) if ts(f.get("at")) and ts(f["at"]).astimezone(CAIRO).date() == local.date()]
    issues = [{"at": max(f["at"] for f in skipped), "info": True,
               "text": f"{len(skipped)} player{'s' if len(skipped) > 1 else ''} skipped by the quality checks: " + ", ".join(f["name"] for f in skipped)}] if skipped else []
    episodes: list[dict] = []  # the reels waiting in queue/, in the order the bot posts them (oldest prepared first)
    try:
        ids = [d["name"] for d in gh(repo, "contents/queue", max_age=0 if TOKEN else 600) if d["type"] == "dir"]
        done = {int(x["tm_id"]) for x in state.get("posts", []) if x.get("tm_id")} | \
               {int(x) for x in state.get("done_before", []) if x}         # other games (duel, odd...) have no tm_id

        def read(i: str) -> dict | None:
            try:
                return json.loads(fetch(f"https://raw.githubusercontent.com/{OWNER}/{repo}/main/queue/{i}/episode.json", max_age=86400, raw=True))
            except Exception:
                return None

        with ThreadPoolExecutor(8) as pool:
            eps = list(pool.map(read, ids))
        episodes = sorted((e for e in eps if e and int(e["tm_id"]) not in done and e.get("caption") and e.get("name_ar")),
                          key=lambda e: e.get("prepared_at", ""))
        queue = len(episodes) if all(eps) else len(ids)
    except Exception:
        queue = None
    step = timedelta(hours=float(sch["interval_hours"]))

    def clamp(t: datetime) -> datetime:
        t = t.astimezone(CAIRO)
        start, until = at_local(t.date(), sch["active_from"]), at_local(t.date(), sch["active_until"])
        if until < start:  # the window runs past midnight
            if t <= until:
                return t
            until += timedelta(days=1)
        return t if start <= t <= until else (start if t < start else at_local(t.date() + timedelta(days=1), sch["active_from"]))

    last = max((ts(x["at"]) for x in state.get("posts", [])), default=None)
    up = []
    if sch.get("slots"):
        # fixed slots, one game each (config.yaml schedule.slots / games). «من اللاعب؟» takes the next player in the
        # queue; the other games pick their players when the reel is made, so only the game is known in advance.
        grace, games = timedelta(hours=float(sch.get("grace_hours", 2))), sch.get("games") or {}
        posted_at = [ts(x["at"]) for x in state.get("posts", []) if ts(x.get("at"))]
        who_i, day = 0, now.astimezone(CAIRO).date()
        while len(up) < 6 and day <= now.astimezone(CAIRO).date() + timedelta(days=2):
            for hhmm in sch["slots"]:
                t = at_local(day, hhmm)
                if t + grace < now or any(abs((a - t).total_seconds()) < 3600 * 1.5 for a in posted_at):
                    continue                              # served, or too late to post (the bot skips it)
                game = games.get(hhmm, "who")
                if game == "who":
                    if queue is not None and who_i >= queue:
                        label, note = GAME_AR["who"], "the queue is empty: the PC must refill it"
                    else:
                        ep = episodes[who_i] if who_i < len(episodes) else {}
                        label = ep.get("name_en") or GAME_AR["who"]
                        note = " · ".join(x for x in (GAME_AR["who"], ep.get("club_en"), ep.get("difficulty")) if x)
                    who_i += 1
                else:
                    label, note = GAME_AR.get(game, game), "players are picked when the reel is made"
                up.append({"at": iso(t), "label": label, "state": "due" if t <= now else "soon", "note": note})
                if len(up) >= 6:
                    break
            day += timedelta(days=1)
    else:
        t = clamp(max(last + step, now - timedelta(hours=2)) if last else now)
        for i in range(6):
            if queue is not None and i >= queue:
                break
            ep = episodes[i] if i < len(episodes) else {}
            up.append({"at": iso(t), "label": ep.get("name_en") or "Reel", "state": "due" if t <= now else "soon",
                       "note": " · ".join(x for x in (ep.get("club_en"), ep.get("difficulty")) if x) or f"every {sch['interval_hours']} hours"})
            t = clamp(t + step)
    for plan in sch.get("recoveries", []):
        target = datetime.fromisoformat(plan["at"]).replace(tzinfo=CAIRO)
        if target + timedelta(hours=1) <= now:
            continue
        day, clock = plan["source"].split("T")
        release = json.loads(repo_file(repo, "cafe/" + day + "/release.json", 300))
        key = "cafe-" + release["episode"] + "-" + plan["part"]
        if any(row.get("id") == key for row in state.get("posts", [])):
            continue
        up.append({"at": iso(target), "label": release["items"][plan["part"]]["title"],
                   "state": "due" if target <= now else "soon", "note": f"Rescheduled from {day} {clock}"})
    per_day = len(sch.get("slots") or []) or 3
    stats, warnings = [], []
    if queue is not None and sch.get("format") != "cafe":
        stats.append({"label": "In queue", "value": f"{queue}", "bad": queue < 4})
        if queue == 0:
            warnings.append({"level": "bad", "text": "The queue is empty: nothing can be posted until your PC refills it"})
        elif queue < 6:
            warnings.append({"level": "warn", "text": f"Only {queue} reels left (about {queue / per_day:.0f} days): the PC has to refill the queue"})
    if HAKAM_LOG.exists() and sch.get("format") != "cafe":
        age = now - datetime.fromtimestamp(HAKAM_LOG.stat().st_mtime, tz=UTC)
        stats.append({"label": "PC refill", "value": f"{age.total_seconds() / 3600:.0f}h ago" if age > timedelta(hours=1) else "just now", "bad": age > timedelta(hours=13)})
        if age > timedelta(hours=13):
            warnings.append({"level": "warn", "text": "The refill task on this PC has not run for over 13 hours"})
        try:
            tail = HAKAM_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-6:]
            if any("error" in line.lower() or "fatal" in line.lower() or "failed" in line.lower() for line in tail):
                warnings.append({"level": "warn", "text": "The last refill on this PC reported an error (see cache/queue_task.log)"})
        except OSError:
            pass
    return finish(p, now, facts, posted, up, issues, warnings, stats, token_facts(repo, now))


# ---------------------------------------------------------------- server

RESERVE = 14


def available_films(repo):
    tree = gh(repo, "git/trees/main?recursive=1", 300)
    if tree.get("truncated"):
        raise ValueError("Incomplete file list")
    paths = {f["path"] for f in tree["tree"] if f["type"] == "blob"}
    return {r["tag_name"] for r in gh(repo, "releases?per_page=100", 300)
            if not r.get("draft") and any(a["name"].endswith(".mp4") and a.get("size", 0) > 0
                                          for a in r.get("assets", []))
            and {f"posts/{r['tag_name']}/instagram.txt", f"posts/{r['tag_name']}/youtube.json",
                 f"covers/{r['tag_name']}.jpg"} <= paths}


def toon(p: dict, now: datetime) -> dict:
    """Toon Ammar: its posts from the toonammar repo (state/posted.json), plus the setup steps still open
    (PROJECTS "setup") until the daily job runs on its own."""
    repo = p["repo"]
    steps = p.get("setup", [])
    left = [text for done, text in steps if not done]
    try:
        posts = json.loads(repo_file(repo, "state/posted.json", 300)).get("posts", [])
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        posts = []
    posted = [{"at": x["at"], "title": x.get("title") or x.get("id", "Film"), "sub": "film", "url": x.get("permalink", "")}
              for x in posts if x.get("at")]
    # the line-up (config.yaml "lineup"): one legend a day; ready = its film's release exists in the repo
    upcoming, ready_n, known = [], 0, False
    try:
        lu = (yaml.safe_load(repo_file(repo, "config.yaml", 300)) or {}).get("lineup") or {}
        ready = available_films(repo)
        done = {x.get("id") for x in posts}
        day = max(datetime.fromisoformat(str(lu.get("start"))).date(), now.astimezone(CAIRO).date())
        if any(ts(x.get("at")) and ts(x["at"]).astimezone(CAIRO).date() == day for x in posts):
            day += timedelta(days=1)                     # today's film already went out
        skipped = {str(d) for d in lu.get("skip_dates", [])}
        for lg in lu.get("legends", []):
            if lg["slug"] in done:
                continue
            while day.isoformat() in skipped:
                day += timedelta(days=1)
            ok = lg["slug"] in ready
            ready_n += ok
            done.add(lg["slug"])
            at = at_local(day, lu.get("time", "18:00"))
            upcoming.append({"at": iso(at), "label": lg["name"], "state": "due" if at < now else "soon",
                             "note": "film ready" if ok else "film still to make (fact-check, script, film)"})
            day += timedelta(days=1)
        known = True
    except Exception:
        upcoming = []
    # the daily job runs in the hakam repo ("Toon Ammar daily"): today's failed runs, and whether one is running
    failed, running, last_failed = [], False, False
    try:
        runs = gh("7akamelahawy", "actions/workflows/toon.yml/runs?per_page=15", 120).get("workflow_runs", [])
        today = now.astimezone(CAIRO).date()
        running = any(r["status"] != "completed" for r in runs)
        done_runs = [r for r in runs if r["status"] == "completed" and r["conclusion"] in ("success", "failure")]
        last_failed = bool(done_runs) and done_runs[0]["conclusion"] == "failure"
        failed = [r for r in done_runs if r["conclusion"] == "failure" and ts(r["created_at"]).astimezone(CAIRO).date() == today]
    except Exception:
        pass
    warn = [{"level": "warn", "text": "To do: " + t} for t in left]
    # the PC studio (Toon Stories folder; anime-football/toon/autopilot.py writes state/studio.json)
    try:
        st = json.loads(repo_file(repo, "state/studio.json", 300))
    except Exception:
        st = {}
    wait_ok, making = len(st.get("waiting_ok", [])), len(st.get("approved", []))
    for pr in st.get("problems", []):
        warn.append({"level": "warn", "text": f"Story {pr['slug']} could not be made yet (the PC tries again)"})
    if not known:
        warn.insert(0, {"level": "warn", "text": "Could not verify the film reserve. Check the lineup and releases."})
    elif ready_n < RESERVE:
        warn.insert(0, {"level": "bad" if ready_n <= 2 else "warn",
                        "text": f"{ready_n} of {RESERVE} days ready. Finish {RESERVE-ready_n} more films. "
                                f"{making} in production, {wait_ok} awaiting checks or animation."})
    if st.get("updated") and (now - datetime.fromisoformat(st["updated"])).days >= 3:
        warn.append({"level": "warn", "text": "The PC has not made films for 3+ days (is it on?)"})
    if last_failed:
        warn.insert(0, {"level": "bad", "text": f"The last daily run failed ({len(failed)} failed today); the watcher tries again every 30 min"})
    facts = {"warnings": warn, "failed": failed, "last_failed": last_failed, "running": running}
    card = finish({**p}, now, facts, posted, upcoming, [], [], [{"label": "Films posted", "value": str(len(posts))},
                                                                  {"label": "Films ready", "value": f"{ready_n}/{RESERVE}" if known else "?",
                                                                   "bad": known and ready_n < RESERVE},
                                                                  {"label": "Being made", "value": str(making)},
                                                                  {"label": "Being checked", "value": str(wait_ok)}], None)
    first = ("Films ready", "Being made", "Being checked", "Failed runs")   # the card shows 4
    card["stats"] = sorted(card["stats"], key=lambda x: first.index(x["label"]) if x["label"] in first else 9)
    if last_failed:
        card["health"] = {"level": "bad", "text": "Daily post failed"}
    elif not known:
        card["health"] = {"level": "warn", "text": "Reserve unverified"}
    elif ready_n < RESERVE:
        card["health"] = {"level": "bad" if ready_n <= 2 else "warn", "text": f"{RESERVE-ready_n} films short of reserve"}
    elif left:
        card["health"] = {"level": "warn", "text": f"Setting up: {len(left)} steps left"}
    card["github"] = "https://github.com/Ammarattia94/7akamelahawy/actions/workflows/toon.yml"
    return card


YT_CHANNEL = "UCXu26K2glngpy6YsAj8m18g"   # حكاوي عمار | Ammar's Tales (hakam Shorts + Toon Ammar films)


def youtube_channel(now: datetime) -> dict:
    """The channel at a glance, from YouTube's public feed (no key): latest videos with their views. Subscribers come
    from 7akamelahawy state/youtube.json once its stats job may read the channel (the new 'youtube' sign-in)."""
    import xml.etree.ElementTree as ET
    ns = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/"}
    root = ET.fromstring(fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={YT_CHANNEL}", None, 600, raw=True))
    vids = []
    for e in root.findall("a:entry", ns):
        st = e.find("m:group/m:community/m:statistics", ns)
        link = e.find("a:link", ns)
        vids.append({"title": e.findtext("a:title", "", ns), "at": e.findtext("a:published", "", ns),
                     "url": link.get("href") if link is not None else "", "views": int(st.get("views", 0)) if st is not None else 0})
    today = now.astimezone(CAIRO).date()
    subs = None
    try:
        subs = json.loads(repo_file("7akamelahawy", "state/youtube.json", 900)).get("subscribers")
    except Exception:
        pass
    best = max(vids, key=lambda v: v["views"], default=None)
    return {"name": root.findtext("a:title", "", ns), "url": f"https://www.youtube.com/channel/{YT_CHANNEL}",
            "subscribers": subs, "today": sum(1 for v in vids if ts(v["at"]) and ts(v["at"]).astimezone(CAIRO).date() == today),
            "views": sum(v["views"] for v in vids), "recent": len(vids), "last": vids[0]["at"] if vids else None,
            "best": best, "videos": vids}


def youtube_card(p: dict, now: datetime) -> dict:
    """The channel: subscribers, views and playlists (7akamelahawy state/youtube.json, from its stats job), today's
    uploads (public feed), and whether each page's posts of today reached YouTube."""
    feed = youtube_channel(now)
    try:
        ch = json.loads(repo_file("7akamelahawy", "state/youtube.json", 600))
    except Exception:
        ch = {}
    today = now.astimezone(CAIRO).date()
    is_today = lambda at: bool(ts(at)) and ts(at).astimezone(CAIRO).date() == today
    notes = []
    # Compare Friday upload records to the recent public channel feed through Sunday.
    weekly_warning = False
    if today.weekday() >= 4 and today.isoformat() >= "2026-12-18":
        friday = (today - timedelta(days=today.weekday()-4)).isoformat()
        try:
            records = json.loads(repo_file("7akamelahawy", "state/weekly.json", 180))
        except Exception:
            records = {}
        public = {v["url"].split("v=")[-1].split("&")[0] for v in feed.get("videos", [])}
        for kind, label in (("hakam", "Hakam"), ("toon", "Toon Ammar")):
            vid = records.get(kind, {}).get(friday, {}).get("youtube")
            # Daily café episodes replaced the Hakam compilation. Toons is
            # scheduled on a separate channel and does not appear in this feed.
            if not vid or kind != "hakam":
                continue
            confirmed = vid in public
            status = "in public feed" if confirmed else "upload recorded, visibility unconfirmed" if vid else "upload unconfirmed"
            late = not confirmed and (today.weekday() > 4 or now.astimezone(CAIRO).hour >= 23)
            weekly_warning |= late
            notes.append({"level": "warn" if late else "info", "text": f"{label} weekly {friday} · {status}"})
    # did today's posts reach YouTube?
    for name, repo in (("حكم القهاوي", "7akamelahawy"), ("Toon Ammar", "toonammar")):
        try:
            posts = [x for x in json.loads(repo_file(repo, "state/posted.json", 300)).get("posts", []) if is_today(x.get("at"))]
        except Exception:
            continue
        on = sum(1 for x in posts if x.get("youtube"))
        if not posts:
            notes.append({"level": "info", "text": f"{name}: nothing posted yet today"})
        elif today.weekday() == 4 and on < len(posts):
            notes.append({"level": "info", "text": f"{name} · {on}/{len(posts)} daily uploads. Friday gives weekly videos priority."})
        elif on == len(posts):
            notes.append({"level": "info", "text": f"{name}: today's post is on YouTube" if on == 1 else
                          f"{name}: all {len(posts)} of today's posts are on YouTube"})
        else:
            miss = [x.get("title") or x.get("name") or x.get("id", "") for x in posts if not x.get("youtube")]
            notes.append({"level": "warn", "text": f"{name}: {on} of {len(posts)} on YouTube; not yet: " + ", ".join(miss)[:160]})
    # playlists
    pls = {x["title"]: x["videos"] for x in ch.get("playlists", [])}
    for want in ("حكم القهاوي", "حكاوي عمار"):
        if want in pls:
            notes.append({"level": "info", "text": f"Playlist {want}: {pls[want]} videos"})
        elif ch.get("error") or not ch:
            notes.append({"level": "warn", "text": f"Playlist {want}: waits for the new YouTube sign-in"})
        else:
            notes.append({"level": "warn", "text": f"Playlist {want}: not made yet (made at the next upload)"})
    if ch.get("error"):
        notes.append({"level": "warn", "text": "Subscribers and channel views: " + ch["error"]})
    n = lambda x: f"{x:,}" if isinstance(x, int) else "—"
    stats = [{"label": "Subscribers", "value": n(ch.get("subscribers"))},
             {"label": "Channel views", "value": n(ch.get("views")) if ch.get("views") is not None else f"{feed['views']:,}*",
              "hint": "" if ch.get("views") is not None else "* the last videos only, until the sign-in"},
             {"label": "Uploaded today", "value": str(feed["today"])}]
    facts = {"warnings": notes, "failed": [], "last_failed": False, "running": False}
    card = finish({**p, "handle": ""}, now, facts, [], [], [], [], stats, None)
    # today's uploads, newest first, with their views
    card["posted"] = [{"at": v["at"], "title": v["title"], "sub": f"{v['views']:,} views", "url": v["url"]}
                      for v in feed.get("videos", []) if is_today(v["at"])]
    card["stats"] = [s for s in card["stats"] if s["label"] not in ("Posted today", "Failed runs")]
    card.update(ig=feed["url"], github="", link_label="YouTube")
    bad_post = any(w["level"] == "warn" and "on YouTube; not yet" in w["text"] for w in notes)
    card["health"] = ({"level": "warn", "text": "Weekly publication unconfirmed"} if weekly_warning else
                      {"level": "warn", "text": "A post did not reach YouTube"} if bad_post else
                      {"level": "warn", "text": "Waiting for the YouTube sign-in"} if ch.get("error") or not ch else
                      {"level": "ok", "text": "All good"})
    return card


def generic(p: dict, now: datetime) -> dict:
    """Any page built the same way as the others: health, today's posts, failures and the token. No schedule."""
    repo = p["repo"]
    facts = run_facts(repo, now, watcher=False)
    try:
        cfg = yaml.safe_load(repo_file(repo, "config.yaml", 900)) or {}
    except Exception:
        cfg = {}
    try:
        posts = json.loads(repo_file(repo, "state/posted.json")).get("posts", [])
    except Exception:
        posts = []
        facts["warnings"].append({"level": "info", "text": "No state/posted.json with a posts list: today's posts cannot be listed"})
    p = {**p, "handle": (cfg.get("brand") or {}).get("handle", "")}
    posted = [{"at": x["at"], "title": x.get("summary") or x.get("title") or x.get("name") or x.get("kind") or "Post",
               "sub": x.get("kind") or x.get("slot") or "", "url": x.get("permalink", "")} for x in posts if isinstance(x, dict) and x.get("at")]
    return finish(p, now, facts, posted, [], [], [], [], token_facts(repo, now))


# ---------------------------------------------------------------- growth and "what works" (every page)
# Each bot's own "Post stats" job reads Instagram every three hours (src/<bot>/igstats.py) and commits
# state/stats.json (numbers per post, last 14 days) and state/growth.json (one row a day: followers, and the
# account's 7-day reach / views when the token may read insights). Each page is shown on its own: no totals.

HK_LABEL = {"who": "Who is the player?", "duel": "Higher or lower value", "odd": "Odd one out", "club": "Guess the club", "tf": "True or false"}
LABELS = {"fantasyguru": FG_LABEL, "hakam": HK_LABEL}


def post_stats(repo: str, posted: list, labels: dict) -> tuple[list, str]:
    """'What works': post types ranked by likes and comments per post. Also adds the numbers to today's posts."""
    try:
        seen = json.loads(repo_file(repo, "state/stats.json", 900))
    except Exception:
        return [], ""                           # no numbers yet: the card simply has no "What works" tab
    rows = list(seen.get("posts", {}).values())
    by_at = {x.get("at"): x for x in rows}
    for x in posted:
        s = by_at.get(x["at"])
        if s:
            x["sub"] = (x["sub"] + " · " if x.get("sub") else "") + f"♥ {s.get('likes', 0)} · 💬 {s.get('comments', 0)}" \
                + (f" · 👁 {s['views']:,}" if s.get("views") is not None else "")
    kinds: dict[str, list] = {}
    for x in rows:
        kinds.setdefault(x.get("kind") or "post", []).append(x)
    works = []
    for kind, group in kinds.items():
        n, likes, comments = len(group), sum(r.get("likes", 0) for r in group), sum(r.get("comments", 0) for r in group)
        views = [r["views"] for r in group if r.get("views") is not None]
        works.append({"label": labels.get(kind, kind.replace("_", " ").capitalize()), "posts": n, "likes": likes, "comments": comments,
                      "avg_likes": round(likes / n, 1), "avg_comments": round(comments / n, 1),
                      "avg_views": round(sum(views) / len(views)) if views else None})
    works.sort(key=lambda w: (-(w["avg_likes"] + 2 * w["avg_comments"]), w["label"]))
    return works, f"last 14 days · read {ts(seen['updated']).astimezone(CAIRO):%H:%M}" if seen.get("updated") else "last 14 days"


def growth(repo: str) -> dict | None:
    """Followers now, the change over 1 / 7 / 30 days, engagement rate and the account's 7-day reach and views."""
    try:
        days = [d for d in json.loads(repo_file(repo, "state/growth.json", 900)).get("days", []) if d.get("followers") is not None]
    except Exception:
        return None
    if not days:
        return None
    days.sort(key=lambda d: d["date"])
    last = days[-1]
    last_day = datetime.fromisoformat(last["date"]).date()

    def change(n: int) -> int | None:
        before = [d for d in days if datetime.fromisoformat(d["date"]).date() <= last_day - timedelta(days=n)]
        return last["followers"] - before[-1]["followers"] if before else None

    rate = None                                 # interactions per post as a share of followers, last 14 days
    try:
        posts = list(json.loads(repo_file(repo, "state/stats.json", 900)).get("posts", {}).values())
        if posts and last["followers"]:
            per_post = sum(p.get("total_interactions", p.get("likes", 0) + p.get("comments", 0)) for p in posts) / len(posts)
            rate = round(100 * per_post / last["followers"], 2)
    except Exception:
        pass
    ins = next((d for d in reversed(days) if any(k.endswith("_7d") for k in d)), {})
    return {"followers": last["followers"], "d1": change(1), "d7": change(7), "d30": change(30), "rate": rate,
            "reach_7d": ins.get("reach_7d"), "views_7d": ins.get("views_7d"), "engaged_7d": ins.get("accounts_engaged_7d"),
            "series": [[d["date"], d["followers"]] for d in days[-30:]], "since": days[0]["date"],
            "read": last.get("read", "")}


def add_numbers(card: dict, p: dict) -> None:
    """Adds 'What works', the growth numbers and a Followers stat (also in the Telegram report) to a page's card."""
    works, note = post_stats(p["repo"], card.get("posted", []), LABELS.get(p.get("kind"), {}))
    g = growth(p["repo"])
    card.update(works=works, works_note=note, growth=g)
    if g:
        card["stats"].insert(2, {"label": "Followers", "value": f"{g['followers']:,}", "bad": bool(g["d7"] and g["d7"] < 0),
                                 "hint": f"{g['d7']:+,} in 7 days" if g["d7"] is not None else ""})


COLLECT = {"fantasyguru": fantasy_guru, "akhbar": pitch_pulse, "hakam": hakam, "toon": toon, "youtube": youtube_card,
           "generic": generic}
snapshot: dict = {"projects": [], "updated": None, "loading": True}
lock, last_seen, force = threading.Lock(), time.time(), threading.Event()


def collect() -> None:
    now = datetime.now(UTC)
    out, results = [], {}

    def one(p: dict) -> None:
        try:
            card = COLLECT.get(p.get("kind"), generic)(p, now)
        except Exception as exc:
            results[p["id"]] = exc
            return
        try:
            if p.get("kind") != "youtube":
                add_numbers(card, p)
        except Exception:
            pass                                # the numbers are extra: the card stands without them
        results[p["id"]] = card

    for attempt in (1, 2):  # a card that failed gets one more try at once: this PC's line to GitHub drops often
        todo = [p for p in PROJECTS if not isinstance(results.get(p["id"]), dict)]
        threads = [threading.Thread(target=one, args=(p,), daemon=True) for p in todo]
        [t.start() for t in threads]
        [t.join(90) for t in threads]
    for p in PROJECTS:
        exc = results.get(p["id"], TimeoutError("took too long"))
        if isinstance(exc, dict):
            out.append(exc)
        else:
            limited = isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 429)
            text = "GitHub's hourly limit is used up; data comes back within the hour" if limited else f"Could not read this agent's data: {type(exc).__name__}: {exc}"
            old = next((x for x in snapshot["projects"] if x["id"] == p["id"]), None)
            out.append({**(old or {**p, "handle": "", "stats": [], "posted": [], "upcoming": [], "issues": [], "token": None, "ig": "",
                                   "github": f"https://github.com/{OWNER}/{p['repo']}/actions", "next": None, "last_post": None}),
                        "health": {"level": "warn", "text": "No fresh data"}, "warnings": [{"level": "warn", "text": text}]})
    local = now.astimezone(CAIRO)
    start = datetime(local.year, local.month, local.day, tzinfo=CAIRO)
    with lock:
        snapshot.update(projects=out, updated=iso(now), loading=False, day_start=iso(start), signed_in=bool(TOKEN), build=BUILD)



def loop() -> None:
    global TOKEN
    TOKEN = github_token()
    while True:
        collect()
        stale = any(p["health"]["text"] == "No fresh data" for p in snapshot["projects"])
        force.wait(15 if stale else 60 if TOKEN else 600)  # a card without fresh data is tried again soon
        force.clear()
        if time.time() - last_seen > 150:  # the window was closed
            os._exit(0)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        global last_seen
        if self.path.startswith("/api/") and not self.path.startswith("/api/v2/"):
            # a window left open from an older version of the app: its page then tells the user to close and reopen it
            self.send_response(410)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"This window is from an older version. Close it and open the dashboard again.")
            return
        last_seen = time.time()
        if self.path.startswith("/api/v2/refresh"):
            force.set()
        if self.path.startswith("/api/v2/action"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            result = action(q.get("do", [""])[0], q.get("id", [""])[0])
            force.set()
            body, kind = json.dumps(result).encode("utf-8"), "application/json; charset=utf-8"
        elif self.path.startswith("/api/"):
            with lock:
                body, kind = json.dumps(snapshot, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"
        else:
            body, kind = (HERE / "dashboard.html").read_bytes(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def open_window() -> None:
    url = f"http://127.0.0.1:{PORT}/"
    for edge in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if Path(edge).exists():
            subprocess.Popen([edge, f"--app={url}", "--window-size=1560,980"])
            return
    webbrowser.open(url)


def export(folder: Path) -> None:
    """The online copy: one read of everything, written as a static page (index.html + data.json)."""
    global TOKEN
    TOKEN = github_token()
    collect()
    folder.mkdir(parents=True, exist_ok=True)
    with lock:
        body = json.dumps({**snapshot, "online": True}, ensure_ascii=False)
    pw = os.environ.get("DASHBOARD_PASSWORD", "")
    if pw:                         # locked: only someone with the password can read the numbers (the page asks)
        import base64
        import hashlib
        import secrets
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        salt, iv, it = secrets.token_bytes(16), secrets.token_bytes(12), 250_000
        key = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, it, 32)
        enc = AESGCM(key).encrypt(iv, body.encode("utf-8"), None)
        b = lambda x: base64.b64encode(x).decode()
        (folder / "data.enc.json").write_text(json.dumps({"salt": b(salt), "iv": b(iv), "iter": it, "data": b(enc)}),
                                             encoding="utf-8")
        (folder / "data.json").unlink(missing_ok=True)
    else:
        (folder / "data.json").write_text(body, encoding="utf-8")
    (folder / "index.html").write_bytes((HERE / "dashboard.html").read_bytes())
    bad = [p["name"] for p in snapshot["projects"] if p["health"]["text"] == "No fresh data"]
    print("exported", snapshot["updated"], "no fresh data for:", bad or "none")


# ---------------------------------------------------------------- Telegram report and the watcher

DOT = {"ok": "🟢", "warn": "🟡", "bad": "🔴"}
MARK = {"bad": "❗", "warn": "⚠️", "info": "ℹ️"}


def report_text(title: str) -> str:
    """The snapshot as one short Telegram message. Only what was read just now: an agent that could not be read says so."""
    esc = html.escape
    now = ts(snapshot["updated"])
    today = now.astimezone(CAIRO).date()

    def hm(at: str) -> str:
        t = ts(at).astimezone(CAIRO)
        return t.strftime("%H:%M") if t.date() == today else t.strftime("%a %H:%M")

    def short(text: str, n: int = 70) -> str:
        text = " ".join(str(text).split())
        return text if len(text) <= n else text[:n - 1].rstrip() + "…"

    out = [f"<b>{esc(title)}</b> · {now.astimezone(CAIRO):%a %d %b, %H:%M} Cairo"]
    for p in snapshot["projects"]:
        if p.get("id") in ("pp", "fg"):
            continue
        if p["health"]["text"] == "No fresh data":
            out += ["", f"⚪ <b>{esc(p['name'])}</b>: could not be read just now, so nothing is reported for it"]
            out += [esc(w["text"]) for w in p["warnings"]]
            continue
        out += ["", f"{DOT.get(p['health']['level'], chr(0x26AA))} <b>{esc(p['name'])}</b>: {esc(p['health']['text'])}"]
        out.append(" · ".join([f"Posted today: {len(p['posted'])}", f"yesterday: {p.get('yesterday', 0)}",
                                 *(f"{esc(x['label'])}: {esc(x['value'])}" + (f" ({esc(x['hint'])})" if x.get("hint") else "")
                                   for x in p["stats"][2:])]))
        if p["posted"]:
            out.append(f"Last post {hm(p['posted'][0]['at'])}: {esc(short(p['posted'][0]['title']))}")
        rows = [i for i in p["issues"] if not i.get("info")] + [i for i in p["issues"] if i.get("info")]  # failures first
        for i in rows[:6]:
            when = f"{hm(i['at'])} " if i.get("at") else ""
            if i.get("info"):
                out.append(f"{MARK['info']} {when}{esc(short(i['text'], 160))}")
            else:
                since = "A later run went through." if i.get("recovered") else "No successful run since."
                why = f" {esc(short(i['why'], 200))}" if i.get("why") else ""
                out.append(f"❌ {when}{esc(i['text'])}.{why} {since} <a href=\"{esc(i['url'])}\">log</a>")
        if len(rows) > 6:
            out.append(f"… and {len(rows) - 6} more notes")
        out += [f"{MARK.get(w['level'], MARK['warn'])} {esc(w['text'])}" for w in p["warnings"]]
        late = [u for u in p["upcoming"] if u.get("at") and u["state"] == "due" and now - ts(u["at"]) > timedelta(minutes=60)]
        if late:
            out.append("Late: " + ", ".join(f"{esc(u['label'])} (was due {hm(u['at'])})" for u in late[:4]))
        if p.get("next"):
            n = p["next"]
            out.append(f"Planned next: {esc(n['label'])}, {hm(n['at'])}" + (f" ({esc(n['note'])})" if n.get("note") else ""))
    text = "\n".join(out)
    if len(text) > 3900:  # Telegram takes 4096 characters; cut at a line end so no tag is left open
        text = text[:text.rfind("\n", 0, 3900)] + "\n… (cut: too long for one message)"
    return text


def telegram(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are not set")
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}).encode()
    last = ""
    for wait in (10, 20, 30):
        try:
            urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body), timeout=wait).close()
            return
        except urllib.error.HTTPError as exc:  # Telegram says why in its answer
            try:
                why = json.loads(exc.read().decode("utf-8")).get("description", "")
            except Exception:
                why = ""
            raise RuntimeError(f"Telegram refused the message ({exc.code}): {why}") from None
        except Exception as exc:  # timeouts and resets: try again
            last = type(exc).__name__
        time.sleep(3)
    raise RuntimeError(f"Telegram could not be reached ({last})")


def send_report(title: str) -> bool:
    """Reads everything afresh and sends it. Nothing kept from an earlier read may end up in a report."""
    global TOKEN
    TOKEN = TOKEN or github_token()
    _cache.clear()
    collect()
    if any(p["health"]["text"] == "No fresh data" for p in snapshot["projects"]):
        time.sleep(20)  # one more try before telling the owner that an agent could not be read
        collect()
    text = report_text(title)
    try:
        telegram(text)
    except RuntimeError as exc:
        print(text)
        print(f"\nNOT SENT: {exc}")
        return False
    print(f"sent: {title}, data read {snapshot['updated']}")
    return True


def due_report(since: datetime, now: datetime) -> str | None:
    """The newest report whose time (Cairo clock) came after `since` and at most three hours ago."""
    day = now.astimezone(CAIRO).date()
    times = sorted(((at_local(d, hhmm), name) for d in (day - timedelta(days=1), day) for hhmm, name in REPORTS.items()), reverse=True)
    return next((name for t, name in times if max(since, now - timedelta(hours=3)) < t <= now), None)


LATE_MIN = 45        # a post this many minutes past its time, still not out, is reported at once


def live_alerts(now: datetime, alerted: set) -> None:
    """Telegram at once (not only in the 09/14/21 reports) when a page's post is late or a page is broken. Each
    problem is sent once per watcher run (about 6 hours)."""
    collect()
    msgs = []
    for p in snapshot["projects"]:
        if p.get("id") in ("pp", "fg"):
            continue
        if p.get("kind") == "youtube" or p["health"]["text"] == "No fresh data":
            continue
        for u in p.get("upcoming", []):
            at = ts(u.get("at"))
            if u.get("state") == "due" and at and now - at > timedelta(minutes=LATE_MIN):
                key = f"late:{p['id']}:{u['label']}:{u['at']}"
                if key not in alerted:
                    alerted.add(key)
                    msgs.append(f"⏰ {p['name']}: «{u['label']}» was due at {at.astimezone(CAIRO):%H:%M} Cairo and is not out yet.")
        if p["health"]["level"] == "bad":
            key = f"bad:{p['id']}:{p['health']['text']}:{now.astimezone(CAIRO):%Y-%m-%d}"
            if key not in alerted:
                alerted.add(key)
                msgs.append(f"🔴 {p['name']}: {p['health']['text']}. {p.get('github') or ''}")
    if msgs:
        telegram("\n".join(msgs))
        print(f"{now:%H:%M} sent {len(msgs)} live alert(s)")


def watch(minutes: float, rebuild: bool, reports: bool) -> None:
    """The clock. GitHub's own schedule runs late or not at all, so this stays running (a workflow restarts it).
    rebuild: every 10 minutes it starts the rebuild of the phone page. The Watch workflow of this repo.
    reports: at each time in REPORTS it sends the Telegram report. The "Dashboard report" workflow of the fantasyguru
             repo, which has the bot's details. A report missed while nothing was running is sent late, up to three hours."""
    global TOKEN
    TOKEN = github_token()
    since = datetime.now(UTC)
    can_send = reports and bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))
    if reports and not can_send:
        print("::warning::The TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets are not set in this repo: no report will be sent.")
    me = re.match(r"[^/]+/([^/]+)/\.github/workflows/([^@]+)@", os.environ.get("GITHUB_WORKFLOW_REF", ""))  # the workflow running this
    if reports and me:
        try:  # carry on from where the run before this one stopped, so no report falls between the two
            runs = gh(me.group(1), f"actions/workflows/{me.group(2)}/runs?per_page=20")["workflow_runs"]
            ends = [ts(r["updated_at"]) for r in runs if r["status"] == "completed" and r["conclusion"] in ("success", "failure")]
            if ends:
                since = max(ends) - timedelta(seconds=30)
        except Exception as exc:
            print(f"could not read when the last run stopped ({type(exc).__name__}): starting from now")
    print(f"watching for {minutes:.0f} minutes" + (", starting a page rebuild every 10 minutes" if rebuild else "")
          + (f", sending the reports due after {since.astimezone(CAIRO):%a %H:%M:%S} Cairo" if can_send else ""))
    stop, next_build, last_try, next_check, alerted = time.time() + minutes * 60, 0.0, 0.0, time.time() + 120, set()
    while True:
        now = datetime.now(UTC)
        if rebuild and time.time() >= next_build:
            next_build = time.time() + 600
            try:
                start_workflow(DASH_REPO, "dashboard.yml")
            except Exception as exc:
                print(f"{now:%H:%M} could not start the page rebuild: {type(exc).__name__}: {exc}")
        name = due_report(since, now) if can_send else None
        if name and time.time() - last_try >= 300:  # a failed send is tried again every 5 minutes
            last_try = time.time()
            try:
                if send_report(f"{name} report"):
                    since = now
            except Exception as exc:
                print(f"{now:%H:%M} the {name} report could not be built: {type(exc).__name__}: {exc}")
        if can_send and time.time() >= next_check:      # every 10 minutes: anything late or broken right now?
            next_check = time.time() + 600
            try:
                live_alerts(now, alerted)
            except Exception as exc:
                print(f"{now:%H:%M} live check failed: {type(exc).__name__}: {exc}")
        if time.time() >= stop:
            return
        time.sleep(30)


def main() -> None:
    if "--export" in sys.argv:
        export(Path(sys.argv[sys.argv.index("--export") + 1]))
        return
    if "--telegram" in sys.argv:
        sys.exit(0 if send_report("Status report") else 1)
    if "--watch" in sys.argv:
        watch(float(sys.argv[sys.argv.index("--watch") + 1]), "--rebuild" in sys.argv, "--reports" in sys.argv)
        return
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:  # already running: just show the window
            open_window()
            return
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=loop, daemon=True).start()
    if "--no-window" not in sys.argv:
        open_window()
    server.serve_forever()


if __name__ == "__main__":
    main()
