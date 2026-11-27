#!/usr/bin/env python3
"""
sb-agents-jira — curses-free Jira data layer for the sb agents dashboard.

HTTP client (urllib only), issue normalisation, status -> column mapping,
board building, card rendering, cache + sync planning/merging. The dashboard
(scripts/sb-agents-dash.py) imports this file via importlib, the same way it
imports sb-agents-helper.py; nothing here touches curses or the helper.
"""

import base64
import copy
import datetime
import json
import math
import os
import re
import socket
import time
import unicodedata
import uuid
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple
from pathlib import Path

# ── Constants ───────────────────────────────────────────────────────────────

JIRA_BASE_URL_DEFAULT = "https://your-org.atlassian.net"
JIRA_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-jira.json"
JIRA_COLUMNS_FILE = Path.home() / ".claude" / "aiw-jira-columns.json"
JIRA_REFRESH_SECS = 120
JIRA_OFFTAB_REFRESH_SECS = 600
JIRA_FULL_SYNC_SECS = 900
JIRA_DONE_DAYS = 14
JIRA_STALE_DAYS = 5
JIRA_SORT_MODES = ("rank", "priority", "updated", "created", "group")
GROUP_TAG_W = 16
JIRA_CARD_LINE_CHOICES = (1, 2)
JIRA_DEFAULT_FOLDED = frozenset({"stage", "deployed", "done", "other"})
JIRA_PINS_PRUNE_DAYS = 30
JIRA_GHOST_TTL_MINS = 10
JIRA_NOTIFY_WINDOW_SECS = 600
JIRA_SPRINT_CACHE_SECS = 3600
JIRA_HIDDEN_PRUNE_DAYS = 30
JIRA_BACKOFF_MIN_SECS = 120
JIRA_BACKOFF_MAX_SECS = 900
JIRA_RETRY_AFTER_DEFAULT = 60
JIRA_SEARCH_PAGE = 100
JIRA_TIMEOUT = 20
JIRA_SEARCH_TIMEOUT = 30
JIRA_EXPAND_LINES = 12
JIRA_COMMENTS_MAX = 25
JIRA_COMMENTS_TTL_SECS = 300
JIRA_DESC_CONFLICT_SECS = 600
JIRA_EDITMETA_TTL_SECS = 3600
JIRA_RADIO_MAX = 6
JIRA_MODAL_DESC_LINES = 6
JIRA_KEY_RE = re.compile(r"\b([A-Z]{2,}-\d+)\b")
# Priority and status names below are example defaults for one Jira scheme. Priority
# and status names are per site: names not listed here sort as "unknown" priority and
# land in the Other column; override columns in the columns file (SB_AGENTS_JIRA_COLUMNS).
JIRA_PRIORITY_DEFAULT = ["Blocker", "Critical", "Major", "Standard", "Minor", "Trivial"]
JIRA_FIXED_FIELDS = ("summary", "status", "assignee", "priority", "labels", "parent", "description")
JIRA_MODAL_SKIP = frozenset(
    {"issuetype", "comment", "attachment", "issuelinks", "timetracking", "worklog"}
)

# EXAMPLE custom field ids, not universal: Jira assigns these per site, so yours
# will differ. Set the real ids for Flagged (multicheckboxes "Impediment"), Sprint
# (gh-sprint) and Feature Flag (text) in the columns file; these are only the
# fallback when it names none.
FIELD_IDS_DEFAULT = {
    "flagged": "customfield_10100",
    "sprint": "customfield_10105",
    "feature_flag": "customfield_12021",
}
JIRA_BASE_FIELDS = [
    "summary", "status", "issuetype", "priority", "assignee", "reporter",
    "labels", "created", "updated", "resolutiondate", "project", "parent",
    "description",
]

ROW_TYPE_GLYPH = {"Bug": "✹", "Epic": "◆", "Sub-task": "↳"}
PRIORITY_MARK = {"Blocker": "!!!", "Critical": "!!", "Major": "!"}
PRIORITY_MARK_TONE = {"Blocker": "key.urgent", "Critical": "key.urgent", "Major": "key.major"}
PRIORITY_RANK = {"Blocker": 0, "Critical": 1, "Major": 2, "Standard": 3, "Minor": 4, "Trivial": 5}
PRIORITY_RANK_UNKNOWN = 3
PRIORITY_TONE = {
    "Blocker": "key.urgent", "Critical": "key.urgent", "Major": "key.major",
    "Minor": "key.low", "Trivial": "key.low",
}


class ToneStyle(NamedTuple):
    color: str | None
    bold: bool = False
    dim: bool = False


JIRA_TONES = {
    "key.urgent": ToneStyle("red", bold=True), "key.major": ToneStyle("yellow"),
    "key.low": ToneStyle(None, dim=True),
    "ghost": ToneStyle(None, dim=True), "blocked": ToneStyle("red"),
    "age.fresh": ToneStyle(None, dim=True), "age.old": ToneStyle("yellow"),
    "age.stale": ToneStyle("red", bold=True),
    "ci.pass": ToneStyle("green"), "ci.fail": ToneStyle("red"),
    "ci.pending": ToneStyle("yellow"), "ci.merged": ToneStyle(None, dim=True),
    "watch": ToneStyle(None, dim=True), "muted": ToneStyle(None, dim=True),
    "emphasis": ToneStyle(None, bold=True),
    "underline": ToneStyle(None),
    "sync.warn": ToneStyle("yellow"),
}
_SGR_COLOR = dict(red="31", yellow="33", green="32")


def _sgr(name, style):
    if name == "underline":
        return "4"
    codes = (["1"] if style.bold else []) + (["2"] if style.dim else [])
    if style.color:
        codes.append(_SGR_COLOR[style.color])
    return ";".join(codes)


TONE_ANSI = {name: _sgr(name, style) for name, style in JIRA_TONES.items()}
PRESET_PREFIXES = ("proj:", "sprint:", "type:", "is:")
FILTER_TOKEN_PREFIXES = ("type", "pri", "label", "proj", "sprint", "pr", "job", "flag", "group", "is")
PR_GLYPH_TONES = (("✓", "ci.pass"), ("✗", "ci.fail"), ("●", "ci.pending"), ("⇡", "ci.merged"))

DEFAULT_COLUMNS = [
    {"id": "progress", "title": "In Progress", "statuses": ["In Progress", "In Development"]},
    {"id": "blocked", "title": "Blocked", "statuses": ["Blocked", "On Hold", "Impeded"]},
    {"id": "review", "title": "In Review", "statuses": ["In Review", "Code Review"]},
    {"id": "ready", "title": "Ready", "statuses": ["Ready for Development"]},
    {"id": "stage", "title": "Stage",
     "statuses": ["Staged", "Staging", "Testing", "QA", "Ready for QA"]},
    {"id": "deploying", "title": "Deploying", "statuses": ["Deploying"]},
    {"id": "deployed", "title": "Deployed", "statuses": ["Deployed"]},
    {"id": "done", "title": "Done",
     "statuses": ["Done", "Done - Deployed", "Closed", "Resolved"]},
    {"id": "other", "title": "Other", "statuses": []},
]
REQUIRED_COLUMN_IDS = tuple(c["id"] for c in DEFAULT_COLUMNS)


def jira_fields(field_ids=None):
    ids = dict(FIELD_IDS_DEFAULT)
    ids.update(field_ids or {})
    return ",".join(
        JIRA_BASE_FIELDS + [ids["flagged"], ids["sprint"], ids["feature_flag"]]
    )


# ── Env / prefs readers ─────────────────────────────────────────────────────

def _env_path(name, default):
    raw = os.environ.get(name, "").strip()
    return Path(raw) if raw else default


def jira_cache_path():
    return _env_path("SB_AGENTS_JIRA_CACHE", JIRA_CACHE_FILE)


def jira_columns_path():
    return _env_path("SB_AGENTS_JIRA_COLUMNS", JIRA_COLUMNS_FILE)


def jira_base_url(env_value=None):
    """SB_AGENTS_JIRA_BASE_URL, else JIRA_DOMAIN (host or URL), else the placeholder.
    env_value(key) reads process env then .env; without it only the process env is read."""
    raw = os.environ.get("SB_AGENTS_JIRA_BASE_URL", "").strip()
    if not raw:
        lookup = env_value or os.environ.get
        domain = (lookup("JIRA_DOMAIN") or "").strip()
        if domain:
            raw = domain if "://" in domain else "https://" + domain
    return raw.rstrip("/") if raw else JIRA_BASE_URL_DEFAULT


def _env_secs(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        secs = float(raw)
    except ValueError:
        return default
    return secs if secs > 0 else 0


def jira_refresh_secs():
    return _env_secs("SB_AGENTS_JIRA_REFRESH_SECS", JIRA_REFRESH_SECS)


def jira_offtab_refresh_secs():
    return _env_secs("SB_AGENTS_JIRA_OFFTAB_REFRESH_SECS", JIRA_OFFTAB_REFRESH_SECS)


def jira_full_sync_secs():
    return _env_secs("SB_AGENTS_JIRA_FULL_SYNC_SECS", JIRA_FULL_SYNC_SECS)


def _pref_or_env_int(prefs, pref_key, env_name, default):
    value = (prefs or {}).get(pref_key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0, int(value))
    raw = os.environ.get(env_name, "").strip()
    if raw:
        try:
            return max(0, int(float(raw)))
        except ValueError:
            pass
    return default


def jira_done_days(prefs=None):
    return _pref_or_env_int(prefs, "jira_done_days", "SB_AGENTS_JIRA_DONE_DAYS", JIRA_DONE_DAYS)


def jira_ghost_ttl_mins(prefs=None):
    return _pref_or_env_int(
        prefs, "jira_ghost_ttl_mins", "SB_AGENTS_JIRA_GHOST_TTL_MINS", JIRA_GHOST_TTL_MINS
    )


def jira_stale_days(prefs=None):
    return _pref_or_env_int(prefs, "jira_stale_days", "SB_AGENTS_JIRA_STALE_DAYS", JIRA_STALE_DAYS)


def jira_sort_mode(prefs=None):
    value = (prefs or {}).get("jira_sort")
    return value if value in JIRA_SORT_MODES else "rank"


def jira_card_lines_pref(prefs=None):
    value = (prefs or {}).get("jira_card_lines")
    if value is None:
        return 1
    if isinstance(value, bool) or value not in JIRA_CARD_LINE_CHOICES:
        return 2
    return value


def jira_collapsed_pref(prefs=None):
    prefs = prefs or {}
    if "jira_collapsed_columns" in prefs:
        return set(prefs["jira_collapsed_columns"] or [])
    return set(JIRA_DEFAULT_FOLDED)


def jira_hide_empty(prefs=None):
    return bool((prefs or {}).get("jira_hide_empty_columns", True))


def jira_notify_enabled(prefs=None):
    if os.environ.get("SB_AGENTS_JIRA_NOTIFY", "").strip() == "0":
        return False
    return bool((prefs or {}).get("jira_notify_watched", True))


def jira_sprint_join(prefs=None):
    return bool((prefs or {}).get("jira_sprint_join", True))


def extract_jira_key(text):
    match = JIRA_KEY_RE.search((text or "").strip().upper())
    return match.group(1) if match else None


def jira_credentials(env_value):
    return (env_value("JIRA_EMAIL") or "").strip(), (env_value("JIRA_API_TOKEN") or "").strip()


# ── Time helpers ────────────────────────────────────────────────────────────

_TIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
)


def parse_jira_time(text):
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    for fmt in _TIME_FORMATS:
        try:
            parsed = datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        return parsed.timestamp()
    return None


def iso_utc(epoch):
    return datetime.datetime.fromtimestamp(
        float(epoch), datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def age_text(iso_or_epoch, now):
    if isinstance(iso_or_epoch, (int, float)) and not isinstance(iso_or_epoch, bool):
        then = float(iso_or_epoch)
    else:
        then = parse_jira_time(iso_or_epoch)
    if then is None:
        return ""
    delta = now - then
    if delta < 60:
        return "now"
    if delta < 3600:
        return "%dm" % (delta // 60)
    if delta < 86400:
        return "%dh" % (delta // 3600)
    return "%dd" % (delta // 86400)


def rel_text(prefix, iso_or_epoch, now):
    age = age_text(iso_or_epoch, now)
    if not age:
        return ""
    return "%s now" % prefix if age == "now" else "%s %s ago" % (prefix, age)


def _now_value(now):
    if now is None:
        return time.time()
    return now() if callable(now) else now


# ── HTTP client ─────────────────────────────────────────────────────────────

class JiraError(Exception):
    """Transport problem (no HTTP status); kind is 'net' or 'timeout'."""

    def __init__(self, kind, msg):
        super().__init__(msg)
        self.kind = kind
        self.msg = msg


def error_kind(status):
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate"
    if isinstance(status, int) and status >= 500:
        return "net"
    return None


def _first_line(text):
    return (str(text).strip().splitlines() or [""])[0]


def _parse_reset(value, now):
    value = (value or "").strip()
    if not value:
        return now + JIRA_RETRY_AFTER_DEFAULT
    try:
        number = float(value)
    except ValueError:
        parsed = parse_jira_time(value)
        return parsed if parsed is not None else now + JIRA_RETRY_AFTER_DEFAULT
    return number if number > 1e9 else now + number


class JiraClient:
    def __init__(self, base_url, email, token, opener=None, now=time.time):
        self.base_url = (base_url or JIRA_BASE_URL_DEFAULT).rstrip("/")
        self.email = email
        self.token = token
        self.opener = opener or urllib.request.urlopen
        self.now = now
        self.retry_at = None
        self.search_incomplete = False

    def _auth_header(self):
        raw = ("%s:%s" % (self.email, self.token)).encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def _note_rate_limit(self, status, headers):
        now = self.now()
        if status == 429:
            try:
                secs = float(headers.get("retry-after", ""))
            except ValueError:
                secs = JIRA_RETRY_AFTER_DEFAULT
            self.retry_at = now + secs
        elif headers.get("x-ratelimit-remaining", "").strip() == "0":
            self.retry_at = _parse_reset(headers.get("x-ratelimit-reset"), now)

    def request(self, method, path, query=None, body=None, timeout=None):
        if self.retry_at is not None and self.retry_at <= self.now():
            self.retry_at = None
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True)
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", self._auth_header())
        req.add_header("Accept", "application/json")
        req.add_header("Content-Type", "application/json")
        try:
            try:
                resp = self.opener(req, timeout=timeout or JIRA_TIMEOUT)
            except urllib.error.HTTPError as exc:
                resp = exc
            status = getattr(resp, "status", None) or getattr(resp, "code", 0)
            raw_headers = getattr(resp, "headers", None)
            headers = {
                str(k).lower(): str(v)
                for k, v in (raw_headers.items() if raw_headers else [])
            }
            raw = resp.read()
            closer = getattr(resp, "close", None)
            if closer:
                closer()
        except (socket.timeout, TimeoutError) as exc:
            raise JiraError("timeout", _first_line(exc) or "timed out")
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            kind = "timeout" if isinstance(reason, (socket.timeout, TimeoutError)) else "net"
            raise JiraError(kind, _first_line(reason))
        except (ConnectionError, OSError) as exc:
            raise JiraError("net", _first_line(exc))
        payload = None
        if raw:
            try:
                payload = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                payload = None
        self._note_rate_limit(status, headers)
        return status, payload, headers

    def get(self, path, query=None, timeout=None):
        return self.request("GET", path, query=query, timeout=timeout)

    def put(self, path, body):
        return self.request("PUT", path, body=body)

    def post(self, path, body):
        return self.request("POST", path, body=body)

    def myself(self):
        status, data, _ = self.get("/rest/api/2/myself")
        if status != 200 or not isinstance(data, dict):
            return status, None
        return status, {
            "accountId": data.get("accountId", ""),
            "displayName": data.get("displayName", ""),
            "emailAddress": data.get("emailAddress", ""),
        }

    def search(self, jql, fields, page_size=JIRA_SEARCH_PAGE):
        query = {"jql": jql, "fields": fields, "maxResults": page_size}
        issues = []
        headers = {}
        self.search_incomplete = False
        while True:
            status, data, headers = self.get(
                "/rest/api/2/search/jql", query=query, timeout=JIRA_SEARCH_TIMEOUT
            )
            if status != 200 or not isinstance(data, dict):
                return status, issues, headers
            issues.extend(i for i in data.get("issues") or [] if isinstance(i, dict))
            token = data.get("nextPageToken")
            if not token or data.get("isLast"):
                return status, issues, headers
            if self.retry_at is not None:
                self.search_incomplete = True
                return status, issues, headers
            query = dict(query, nextPageToken=token)

    def issue(self, key, fields):
        status, data, _ = self.get(
            "/rest/api/2/issue/" + urllib.parse.quote(key, safe=""),
            query={"fields": fields},
        )
        return status, data

    def active_sprint(self, project):
        status, data, _ = self.get("/rest/agile/1.0/board", query={"projectKeyOrId": project})
        if status != 200:
            return status, None
        boards = data.get("values") if isinstance(data, dict) else None
        if not boards:
            return 200, None
        status, data, _ = self.get(
            "/rest/agile/1.0/board/%s/sprint" % boards[0].get("id"), query={"state": "active"}
        )
        if status != 200:
            return status, None
        sprints = data.get("values") if isinstance(data, dict) else None
        if not sprints:
            return 200, None
        return 200, {"id": sprints[0].get("id"), "name": sprints[0].get("name", "")}

    def add_to_sprint(self, sprint_id, keys):
        status, data, _ = self.post(
            "/rest/agile/1.0/sprint/%s/issue" % sprint_id, {"issues": list(keys)}
        )
        return status, data

    def set_description(self, key, text):
        status, data, _ = self.put(
            "/rest/api/2/issue/" + urllib.parse.quote(key, safe=""),
            {"fields": {"description": text}},
        )
        return status, data

    def editmeta(self, key):
        status, data, _ = self.get(
            "/rest/api/2/issue/%s/editmeta" % urllib.parse.quote(key, safe="")
        )
        if status == 200:
            ok = isinstance(data, dict) and isinstance(data.get("fields"), dict)
            return status, data["fields"] if ok else None
        return status, data

    def update_fields(self, key, body):
        status, data, _ = self.put(
            "/rest/api/2/issue/" + urllib.parse.quote(key, safe=""), body
        )
        return status, data

    def transitions(self, key):
        status, data, _ = self.get(
            "/rest/api/2/issue/%s/transitions" % urllib.parse.quote(key, safe="")
        )
        if status != 200 or not isinstance(data, dict):
            return status, None
        return status, [t for t in data.get("transitions") or [] if isinstance(t, dict)]

    def transition(self, key, transition_id):
        status, data, _ = self.post(
            "/rest/api/2/issue/%s/transitions" % urllib.parse.quote(key, safe=""),
            {"transition": {"id": str(transition_id)}},
        )
        return status, data

    def assign(self, key, account_id):
        status, data, _ = self.put(
            "/rest/api/2/issue/%s/assignee" % urllib.parse.quote(key, safe=""),
            {"accountId": account_id},
        )
        return status, data

    def assignable_users(self, key, query, max_results=20):
        status, data, _ = self.get(
            "/rest/api/2/user/assignable/search",
            query={"issueKey": key, "query": query, "maxResults": max_results},
        )
        if status != 200 or not isinstance(data, list):
            return status, None
        return status, [
            {
                "accountId": u.get("accountId", ""),
                "displayName": u.get("displayName", ""),
                "emailAddress": u.get("emailAddress", ""),
            }
            for u in data if isinstance(u, dict)
        ]

    def comments(self, key, max_results=JIRA_COMMENTS_MAX):
        status, data, _ = self.get(
            "/rest/api/2/issue/%s/comment" % urllib.parse.quote(key, safe=""),
            query={"orderBy": "-created", "maxResults": max_results},
        )
        if status != 200 or not isinstance(data, dict):
            return status, None
        raw = [c for c in data.get("comments") or [] if isinstance(c, dict)]
        return status, [normalize_comment(c) for c in reversed(raw)]

    def add_comment(self, key, text):
        status, data, _ = self.post(
            "/rest/api/2/issue/%s/comment" % urllib.parse.quote(key, safe=""),
            {"body": text},
        )
        if status in (200, 201) and isinstance(data, dict):
            return status, normalize_comment(data)
        return status, data


# ── Issue normalisation ─────────────────────────────────────────────────────

def _person(value):
    if not isinstance(value, dict):
        return None
    return {
        "accountId": value.get("accountId", ""),
        "displayName": value.get("displayName", ""),
    }


def _pick_sprint(value):
    if not isinstance(value, list):
        return None
    entries = [e for e in value if isinstance(e, dict)]
    if not entries:
        return None
    chosen = next((e for e in entries if e.get("state") == "active"), entries[-1])
    return {
        "id": chosen.get("id"),
        "name": chosen.get("name", ""),
        "state": chosen.get("state", ""),
    }


def normalize_issue(raw, field_ids=None, base_url=JIRA_BASE_URL_DEFAULT, now=None):
    ids = dict(FIELD_IDS_DEFAULT)
    ids.update(field_ids or {})
    fields = raw.get("fields") or {}
    key = raw.get("key", "")
    status = fields.get("status") or {}
    category = status.get("statusCategory") or {}
    parent = fields.get("parent")
    parent_out = None
    if isinstance(parent, dict) and parent.get("key"):
        parent_out = {
            "key": parent["key"],
            "summary": (parent.get("fields") or {}).get("summary", ""),
        }
    description = fields.get("description")
    feature_flag = fields.get(ids["feature_flag"])
    flagged = fields.get(ids["flagged"])
    return {
        "key": key,
        "id": raw.get("id", ""),
        "project": (fields.get("project") or {}).get("key", key.split("-")[0]),
        "summary": fields.get("summary") or "",
        "status": status.get("name", ""),
        "status_category": category.get("key", ""),
        "type": (fields.get("issuetype") or {}).get("name", ""),
        "priority": (fields.get("priority") or {}).get("name", ""),
        "labels": [l for l in (fields.get("labels") or []) if isinstance(l, str)],
        "assignee": _person(fields.get("assignee")),
        "reporter": _person(fields.get("reporter")),
        "created": fields.get("created"),
        "updated": fields.get("updated"),
        "resolved": fields.get("resolutiondate") or None,
        "parent": parent_out,
        "sprint": _pick_sprint(fields.get(ids["sprint"])),
        "flagged": bool(flagged) if isinstance(flagged, list) else False,
        "feature_flag": feature_flag if isinstance(feature_flag, str) else "",
        "description": description if isinstance(description, str) else "",
        "custom": {
            fid: value for fid, value in fields.items() if fid.startswith("customfield_")
        },
        "url": "%s/browse/%s" % (base_url.rstrip("/"), key),
        "fetched_at": iso_utc(_now_value(now)),
    }


def normalize_comment(raw):
    body = raw.get("body")
    return {
        "id": str(raw.get("id", "")),
        "author": _person(raw.get("author")),
        "body": body if isinstance(body, str) else "",
        "created": raw.get("created"),
        "updated": raw.get("updated"),
    }


def write_error_message(status, data):
    fallback = "HTTP %s" % status
    if not isinstance(data, dict):
        return fallback
    messages = data.get("errorMessages")
    if isinstance(messages, list) and messages and messages[0]:
        return str(messages[0])
    errors = data.get("errors")
    if isinstance(errors, dict) and errors:
        field, msg = next(iter(errors.items()))
        return "%s: %s" % (field, msg)
    return fallback


def needs_fields_message(data):
    errors = data.get("errors") if isinstance(data, dict) else None
    if not isinstance(errors, dict) or not errors:
        return None
    return "Needs fields (%s): o to finish in the browser" % ", ".join(errors)


def _transition_sort_id(entry):
    raw = str(entry.get("id", ""))
    return (0, int(raw), "") if raw.isdigit() else (1, 0, raw)


def dedupe_transitions(raw, config=None):
    config = config or default_columns_config()
    by_to = {}
    for t in raw or []:
        if not isinstance(t, dict):
            continue
        to = t.get("to") if isinstance(t.get("to"), dict) else {}
        to_name = to.get("name") or ""
        if not to_name:
            continue
        category = (to.get("statusCategory") or {}).get("key", "")
        entry = {
            "id": str(t.get("id", "")),
            "name": t.get("name") or "",
            "to": to_name,
            "category": category if isinstance(category, str) else "",
            "via": "",
        }
        by_to.setdefault(to_name, []).append(entry)
    out = []
    for to_name, entries in by_to.items():
        exact = [e for e in entries if e["name"] == to_name]
        chosen = exact[0] if exact else min(entries, key=_transition_sort_id)
        chosen["via"] = chosen["name"] if chosen["name"] != to_name else ""
        out.append(chosen)
    ranked = [
        s.strip().lower() for col in config["columns"] for s in col.get("statuses", [])
    ]

    def order(entry):
        low = entry["to"].strip().lower()
        return (ranked.index(low) if low in ranked else len(ranked), low)

    return sorted(out, key=order)


def common_destinations(per_key):
    lists = [[e["to"] for e in entries] for entries in per_key.values()]
    if not lists:
        return []
    shared = set(lists[0]).intersection(*lists[1:])
    return [to for to in lists[0] if to in shared]


def ghost_visible(key, ghosts, session, ttl_mins, now):
    if key not in ghosts:
        return True
    if key in session:
        return True
    if ttl_mins is None:
        return False
    at = parse_jira_time((ghosts[key] or {}).get("at"))
    return at is not None and at + ttl_mins * 60 > now


def is_hidden(issue, hidden):
    return bool(hidden) and hidden.get(issue["key"]) == issue.get("updated")


def prune_hidden(cache):
    hidden = cache.get("hidden")
    if not isinstance(hidden, dict):
        return []
    issues = cache.get("issues") or {}
    dropped = [
        key for key, stamp in hidden.items()
        if key not in issues or issues[key].get("updated") != stamp
    ]
    for key in dropped:
        del hidden[key]
    return dropped


def push_recent_assignee(cache, user, cap=20):
    recent = cache.setdefault("assignees_recent", [])
    if not user.get("accountId"):
        return recent
    entry = {
        "accountId": user["accountId"],
        "displayName": user.get("displayName", ""),
        "emailAddress": user.get("emailAddress", ""),
    }
    recent[:] = [entry] + [u for u in recent if u.get("accountId") != entry["accountId"]]
    del recent[cap:]
    return recent


def first_name(display_name):
    parts = (display_name or "").split()
    return parts[0] if parts else ""


def has_rich_blocks(text):
    if not text:
        return False
    return bool(
        re.search(r"!\S[^!\n]*!", text)
        or re.search(r"\{(adf|panel|expand)\b", text, re.I)
    )


def comments_fresh(entry, now, ttl=JIRA_COMMENTS_TTL_SECS):
    if not isinstance(entry, dict):
        return False
    fetched = parse_jira_time(entry.get("fetched_at"))
    return fetched is not None and now - fetched <= ttl


def editmeta_key(issue):
    return "%s/%s" % (issue["project"], issue["type"])


def editmeta_fresh(entry, now, ttl=JIRA_EDITMETA_TTL_SECS):
    return comments_fresh(entry, now, ttl)


def widget_for(field_id, meta):
    ops = meta.get("operations")
    if ops is None or ops == []:
        return "readonly"
    schema = meta.get("schema") or {}
    kind = schema.get("type")
    custom = schema.get("custom") or ""
    if kind == "priority":
        return "radio"
    if kind == "option":
        return "radio" if len(meta.get("allowedValues") or []) <= JIRA_RADIO_MAX else "picker"
    if kind == "array":
        items = schema.get("items")
        if items == "option":
            return "checkboxes"
        if items == "string":
            return "labels"
        return "readonly"
    if kind == "string":
        if not custom or custom.endswith(":textfield"):
            return "text"
        return "readonly"
    if kind == "number":
        return "number"
    return "readonly"


def option_list(meta):
    return [
        {"id": str(v.get("id")), "value": v.get("value") or v.get("name") or ""}
        for v in meta.get("allowedValues") or [] if isinstance(v, dict)
    ]


def _fixed_descriptors(meta_fields):
    meta_fields = meta_fields or {}
    prio_meta = meta_fields.get("priority") or {}
    names = [
        v.get("name") for v in prio_meta.get("allowedValues") or []
        if isinstance(v, dict) and v.get("name")
    ] or list(JIRA_PRIORITY_DEFAULT)

    def desc(fid, name, widget, **extra):
        meta = meta_fields.get(fid) or {}
        out = {
            "id": fid, "name": meta.get("name") or name, "widget": widget, "options": [],
            "required": bool(meta.get("required")), "fixed": True, "readonly_reason": "",
        }
        out.update(extra)
        return out

    return [
        desc("summary", "Summary", "text"),
        desc("status", "Status", "status"),
        desc("assignee", "Assignee", "assignee"),
        desc("priority", "Priority", "radio", options=[{"id": n, "value": n} for n in names]),
        desc("labels", "Labels", "labels"),
        desc("parent", "Parent", "readonly", readonly_reason="(read-only)"),
        desc("description", "Description", "description"),
    ]


def editable_fields(meta_fields, field_ids=None):
    descs = _fixed_descriptors(meta_fields)
    for fid, meta in (meta_fields or {}).items():
        if fid in JIRA_FIXED_FIELDS or fid in JIRA_MODAL_SKIP or not isinstance(meta, dict):
            continue
        widget = widget_for(fid, meta)
        reason = ""
        if meta.get("operations") in (None, []):
            reason = "(read-only)"
        elif widget == "readonly":
            reason = "(edit in browser)"
        descs.append({
            "id": fid, "name": meta.get("name") or fid, "widget": widget,
            "options": option_list(meta) if widget in ("radio", "picker", "checkboxes") else [],
            "required": bool(meta.get("required")), "fixed": False,
            "readonly_reason": reason,
        })
    return descs


def extra_fields_for(descs):
    skip = set(JIRA_BASE_FIELDS) | {"status", "assignee", "parent"}
    return sorted(d["id"] for d in descs if d["id"] not in skip)


def raw_display(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    if isinstance(value, dict):
        for name in ("value", "name", "displayName", "key", "id"):
            if value.get(name) is not None:
                return raw_display(value[name])
        return ""
    if isinstance(value, list):
        return ", ".join(raw_display(v) for v in value)
    return str(value)


def current_value(issue, desc):
    fid = desc["id"]
    if fid == "summary":
        return issue["summary"]
    if fid == "status":
        return issue["status"]
    if fid == "assignee":
        return (issue.get("assignee") or {}).get("displayName") or "Unassigned"
    if fid == "priority":
        return issue["priority"]
    if fid == "labels":
        return list(issue["labels"])
    if fid == "parent":
        parent = issue.get("parent")
        return "%s  %s" % (parent["key"], parent["summary"]) if parent else ""
    if fid == "description":
        return issue["description"]
    raw = (issue.get("custom") or {}).get(fid)
    widget = desc["widget"]
    if widget == "checkboxes":
        return sorted(str(v["id"]) for v in raw or [] if isinstance(v, dict) and "id" in v)
    if widget in ("radio", "picker"):
        return str(raw["id"]) if isinstance(raw, dict) and "id" in raw else None
    if widget == "text":
        return raw if isinstance(raw, str) else ""
    if widget == "number":
        return raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
    if widget == "labels":
        return [v for v in raw or [] if isinstance(v, str)]
    return raw_display(raw)


def display_value(desc, value):
    widget = desc["widget"]
    if widget in ("checkboxes", "radio", "picker"):
        names = {o["id"]: o["value"] for o in desc.get("options") or []}
        ids = value if isinstance(value, list) else ([] if value is None else [value])
        return ", ".join(names.get(i, str(i)) for i in ids)
    if widget == "labels":
        return ", ".join(value or [])
    if widget == "number":
        return raw_display(value)
    if value is None:
        return ""
    return value if isinstance(value, str) else raw_display(value)


def parse_number(text):
    text = (text or "").strip()
    if not text:
        return None
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("not a number")
    return int(number) if number.is_integer() else number


def parse_labels(text):
    out = []
    for token in re.split(r"[,\s]+", text or ""):
        token = token.strip()
        if token and token not in out:
            out.append(token)
    return out


def build_update_body(pending, descs, original):
    by_id = {d["id"]: d for d in descs}
    fields, update = {}, {}
    for fid, value in pending.items():
        desc = by_id.get(fid)
        if desc is None:
            continue
        widget = desc["widget"]
        if widget == "text":
            fields[fid] = value if fid == "summary" else (value or None)
        elif widget == "number":
            fields[fid] = value
        elif widget in ("radio", "picker"):
            key = "name" if fid == "priority" else "id"
            fields[fid] = None if value is None else {key: value}
        elif widget == "checkboxes":
            fields[fid] = [{"id": v} for v in value]
        elif widget == "labels":
            orig = (original or {}).get(fid) or []
            ops = [{"add": x} for x in value if x not in orig]
            ops += [{"remove": x} for x in orig if x not in value]
            if ops:
                update[fid] = ops
        elif widget == "description":
            fields[fid] = value
    body = {}
    if fields:
        body["fields"] = fields
    if update:
        body["update"] = update
    return body


def error_field_ids(data):
    errors = data.get("errors") if isinstance(data, dict) else None
    return list(errors) if isinstance(errors, dict) else []


def field_error_text(status, data, descs):
    errors = data.get("errors") if isinstance(data, dict) else None
    messages = data.get("errorMessages") if isinstance(data, dict) else None
    has_message = isinstance(messages, list) and messages and messages[0]
    if isinstance(errors, dict) and errors and not has_message:
        fid, msg = next(iter(errors.items()))
        name = next((d["name"] for d in descs if d["id"] == fid), fid)
        return "%s: %s" % (name, msg)
    return write_error_message(status, data)


# ── Wiki markup rendering ───────────────────────────────────────────────────

_BLOCK_OPEN_RE = re.compile(r"^\{(code|noformat)(?::[^}]*)?\}")
_HEADING_RE = re.compile(r"^h[1-6]\.\s*(.*)")
_RULE_RE = re.compile(r"^-{4,}\s*$")
_LIST_RE = re.compile(r"^(?:[*#]+ |- )")
_INLINE_RE = re.compile(
    r"(?P<strong>(?<!\w)\*(\S(?:[^*\n]*?\S)?)\*(?!\w))"
    r"|(?P<mono>\{\{(.+?)\}\})"
    r"|(?P<link>\[([^\]|]+)\|[^\]]+\])"
    r"|(?P<url>\[((?:https?|mailto):[^\]]+)\])"
    r"|(?P<color>\{color(?::[^}]*)?\})"
)
_INLINE_STYLES = (("strong", 2, "emphasis"), ("mono", 4, "muted"), ("link", 6, "underline"),
                  ("url", 8, "underline"))


def line_text(line):
    return "".join(seg[0] for seg in line)


def _inline_segments(text):
    out = []
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], ""))
        for group, idx, style in _INLINE_STYLES:
            if m.group(group) is not None:
                out.append((m.group(idx), style))
                break
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], ""))
    return out


def _wrap_chars(chars, width):
    rows = []
    start, n = 0, len(chars)
    while True:
        cols, i = 0, start
        while i < n:
            cw = cell_width(chars[i][0])
            if cols + cw > width and i > start:
                break
            cols += cw
            i += 1
        if i >= n:
            rows.append(chars[start:n])
            return rows
        cut = i
        if chars[i][0] != " ":
            for j in range(i - 1, start, -1):
                if chars[j][0] == " ":
                    cut = j + 1
                    break
        rows.append(chars[start:cut])
        start = cut
        while start < n and chars[start][0] == " ":
            start += 1
        if start >= n:
            return rows


def _merge_chars(chars):
    out = []
    for ch, style in chars:
        if out and out[-1][1] == style:
            out[-1] = (out[-1][0] + ch, style)
        else:
            out.append((ch, style))
    return out


def _wrap_segments(segments, width):
    chars = [(ch, style) for text, style in segments for ch in text]
    rows = []
    for row in _wrap_chars(chars, width):
        while row and row[-1][0] == " ":
            row = row[:-1]
        rows.append(_merge_chars(row) or [("", "")])
    return rows


def _code_rows(raw, width):
    inner = max(1, width - 2)
    chars = [(ch, "muted") for ch in raw]
    rows = []
    start = 0
    while True:
        cols, i = 0, start
        while i < len(chars):
            cw = cell_width(chars[i][0])
            if cols + cw > inner and i > start:
                break
            cols += cw
            i += 1
        rows.append([("  " + "".join(c for c, _ in chars[start:i]), "muted")])
        if i >= len(chars):
            return rows
        start = i


def _is_blank(line):
    return line == [("", "")]


def render_wiki_lines(text, width):
    width = max(1, width)
    if not isinstance(text, str) or not text.strip():
        return [[("(no description)", "muted")]]
    out = []
    block = None
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        rest = raw
        if block is None:
            opener = _BLOCK_OPEN_RE.match(raw)
            if opener:
                block = opener.group(1)
                rest = raw[opener.end():]
        if block is not None:
            closer = re.search(r"\{%s\}" % block, rest)
            body = rest[:closer.start()] if closer else rest
            if body or (not closer and rest):
                out.extend(_code_rows(body, width))
            if not closer:
                continue
            block = None
            rest = rest[closer.end():]
            if not rest.strip():
                continue
        if not rest.strip():
            out.append([("", "")])
            continue
        heading = _HEADING_RE.match(rest)
        if heading:
            plain = "".join(t for t, _ in _inline_segments(heading.group(1)))
            out.extend(_wrap_segments([(plain, "emphasis")], width))
        elif _RULE_RE.match(rest):
            out.append([("─" * width, "muted")])
        else:
            marker = _LIST_RE.match(rest)
            segments = _inline_segments(rest[marker.end():] if marker else rest)
            if marker:
                segments = [(marker.group(0), "")] + segments
            out.extend(_wrap_segments(segments, width))
    lines = []
    for line in out:
        if _is_blank(line) and (not lines or _is_blank(lines[-1])):
            continue
        lines.append(line)
    while lines and _is_blank(lines[-1]):
        lines.pop()
    return lines or [[("(no description)", "muted")]]


# ── Columns ─────────────────────────────────────────────────────────────────

def default_columns():
    return copy.deepcopy(DEFAULT_COLUMNS)


def default_columns_config():
    return {
        "columns": default_columns(),
        "blocked_by_flag": True,
        "field_ids": dict(FIELD_IDS_DEFAULT),
    }


def load_columns_config(path=None):
    config = default_columns_config()
    try:
        data = json.loads(Path(path or jira_columns_path()).read_text())
    except (OSError, ValueError):
        return config
    if not isinstance(data, dict):
        return config
    defaults = {c["id"]: c for c in DEFAULT_COLUMNS}
    columns = []
    seen = set()
    for entry in data.get("columns") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        col_id = entry["id"]
        if col_id in seen:
            continue
        seen.add(col_id)
        base = defaults.get(col_id, {})
        title = entry.get("title")
        statuses = entry.get("statuses")
        columns.append({
            "id": col_id,
            "title": title if isinstance(title, str) and title else base.get("title", col_id.title()),
            "statuses": [s for s in statuses if isinstance(s, str)]
            if isinstance(statuses, list) else list(base.get("statuses", [])),
        })
    for col in DEFAULT_COLUMNS:
        if col["id"] not in seen:
            columns.append(copy.deepcopy(col))
    config["columns"] = columns
    config["blocked_by_flag"] = bool(data.get("blocked_by_flag", True))
    if isinstance(data.get("field_ids"), dict):
        config["field_ids"].update(
            {k: v for k, v in data["field_ids"].items() if isinstance(v, str)}
        )
    return config


def save_columns_config(config, path=None):
    data = {
        "columns": [
            {"id": c["id"], "title": c["title"], "statuses": list(c.get("statuses", []))}
            for c in config["columns"]
        ],
        "blocked_by_flag": bool(config.get("blocked_by_flag", True)),
        "field_ids": dict(config.get("field_ids") or {}),
    }
    target = Path(path or jira_columns_path())
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, target)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def parse_status_list(text):
    out = []
    seen = set()
    for part in (text or "").split(","):
        name = part.strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out


def column_for(issue, config):
    if issue.get("flagged") and config.get("blocked_by_flag", True):
        return "blocked"
    status = (issue.get("status") or "").strip().lower()
    for col in config["columns"]:
        if any(status == s.strip().lower() for s in col.get("statuses", [])):
            return col["id"]
    if issue.get("status_category") == "done":
        return "done"
    return "other"


# ── Filter + board ──────────────────────────────────────────────────────────

def _haystack(card):
    assignee = card.get("assignee") or {}
    sprint = card.get("sprint") or {}
    parent = card.get("parent") or {}
    parts = [
        card.get("key", ""), card.get("summary", ""), " ".join(card.get("labels") or []),
        card.get("status", ""), card.get("type", ""), card.get("priority", ""),
        card.get("project", ""), assignee.get("displayName", ""),
        (card.get("reporter") or {}).get("displayName", ""),
        sprint.get("name", ""), parent.get("key", ""),
    ]
    return " ".join(parts).lower()


def _raw_tokens(query):
    return re.findall(r'(?:[^\s"]|"[^"]*"?)+', query or "")


def parse_filter(query):
    """[(negate, prefix | None, value)]; a double-quoted value may contain spaces."""
    out = []
    for raw in _raw_tokens(query):
        negate = raw.startswith("-")
        body = (raw[1:] if negate else raw).replace('"', "")
        if not body:
            continue
        head, sep, rest = body.partition(":")
        if sep and head.lower() in FILTER_TOKEN_PREFIXES:
            if not rest:
                continue
            out.append((negate, head.lower(), rest))
        else:
            out.append((negate, None, body))
    return out


def _prefix_or_equal(actual, value):
    actual = (actual or "").lower()
    return actual == value or actual.startswith(value)


def _token_match(card, prefix, value, identity, watched):
    v = value.lower()
    links = card.get("links") or {}
    if prefix == "type":
        return _prefix_or_equal(card.get("type"), v)
    if prefix == "pri":
        return _prefix_or_equal(card.get("priority"), v)
    if prefix == "label":
        return v in [str(x).lower() for x in card.get("labels") or []]
    if prefix == "proj":
        return (card.get("project") or "").lower() == v
    if prefix == "sprint":
        sprint = card.get("sprint")
        if v == "none":
            return not sprint
        if not sprint:
            return False
        if v in ("active", "future"):
            return (sprint.get("state") or "").lower() == v
        return v in (sprint.get("name") or "").lower()
    if prefix == "pr":
        return bool(links.get("prs")) if v == "any" else (v == "none" and not links.get("prs"))
    if prefix == "job":
        has = links.get("jobs", 0) > 0
        return has if v == "any" else (v == "none" and not has)
    if prefix == "flag":
        flag = card.get("feature_flag") or ""
        if v == "any":
            return bool(flag)
        if v == "none":
            return not flag
        return v in flag.lower()
    if prefix == "group":
        group = card.get("group") or ""
        if v == "any":
            return bool(group)
        if v == "none":
            return not group
        return v in group.lower()
    if prefix == "is":
        if v == "all":
            return True
        if v == "mine":
            mine = (identity or {}).get("accountId")
            return bool(mine) and (card.get("assignee") or {}).get("accountId") == mine
        if v == "watched":
            return card.get("key") in watched
        if v == "ghost":
            return bool(card.get("ghost"))
    return False


def filter_matches(card, query, identity=None, watched=()):
    hay = None
    for negate, prefix, value in parse_filter(query):
        if prefix is None:
            if hay is None:
                hay = _haystack(card)
            hit = value.lower() in hay
        else:
            hit = _token_match(card, prefix, value, identity, watched)
        if hit == negate:
            return False
    return True


def preset_tokens(search):
    return " ".join(t for t in _raw_tokens(search) if t.lower().startswith(PRESET_PREFIXES))


def strip_prefix(search, prefix):
    prefix = prefix.lower()
    return " ".join(t for t in _raw_tokens(search) if not t.lower().startswith(prefix))


def set_token(search, token):
    prefix = token.split(":")[0] + ":"
    base = strip_prefix(search, prefix)
    if token == "is:all":
        return base
    return (base + " " + token).strip()


def clear_presets(search):
    return " ".join(t for t in _raw_tokens(search) if not t.lower().startswith(PRESET_PREFIXES))


def _sprint_token(name):
    return 'sprint:"%s"' % name if any(ch.isspace() for ch in name) else "sprint:" + name


def preset_sections(issues, pins, ghosts, identity):
    items = list(issues.values()) if isinstance(issues, dict) else list(issues or [])
    watched = set((pins or {}).get("watched") or [])
    ghosts = ghosts or {}
    mine_id = (identity or {}).get("accountId")
    projects, types, sprints = {}, {}, {}
    counts = {"active": 0, "future": 0, "none": 0, "mine": 0, "watched": 0, "ghost": 0}
    for issue in items:
        if issue.get("project"):
            projects[issue["project"]] = projects.get(issue["project"], 0) + 1
        if issue.get("type"):
            types[issue["type"]] = types.get(issue["type"], 0) + 1
        sprint = issue.get("sprint")
        if sprint:
            state = (sprint.get("state") or "").lower()
            if state in ("active", "future"):
                counts[state] += 1
            if sprint.get("name"):
                sprints[sprint["name"]] = sprints.get(sprint["name"], 0) + 1
        else:
            counts["none"] += 1
        if mine_id and (issue.get("assignee") or {}).get("accountId") == mine_id:
            counts["mine"] += 1
        if issue.get("key") in watched:
            counts["watched"] += 1
        if issue.get("key") in ghosts:
            counts["ghost"] += 1
    by_count = lambda d: sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        ("Project", [("proj:" + k, k, n) for k, n in by_count(projects)]),
        ("Sprint", [
            ("sprint:active", "active", counts["active"]),
            ("sprint:future", "future", counts["future"]),
            ("sprint:none", "none", counts["none"]),
        ] + [(_sprint_token(k), k, sprints[k]) for k in sorted(sprints)]),
        ("Type", [("type:" + k, k, n) for k, n in by_count(types)]),
        ("Scope", [
            ("is:mine", "mine", counts["mine"]),
            ("is:watched", "watched", counts["watched"]),
            ("is:ghost", "ghosts", counts["ghost"]),
            ("is:all", "all", len(items)),
        ]),
    ]


def sort_cards(cards, mode="rank", now=None):
    cards = list(cards)
    if mode == "priority":
        def secondary(c):
            return PRIORITY_RANK.get(c.get("priority"), PRIORITY_RANK_UNKNOWN)
    elif mode in ("updated", "created"):
        def secondary(c):
            ts = parse_jira_time(c.get(mode))
            return (1, 0) if ts is None else (0, -ts)
    elif mode == "group":
        def secondary(c):
            return (0, c["group"].lower()) if c.get("group") else (1, "")
    else:
        def secondary(c):
            return 0
    return sorted(cards, key=lambda c: (-(c.get("tier") or 0), secondary(c)))


def jira_links_map(jobs, sidecar, issues, prs, name_of=None, branch_of=None):
    """{key: {"jobs": [(job_id, source)], "prs": [(url, source)]}} for every known key."""
    name_of = name_of or (lambda job, meta: meta.get("name") or job.get("name") or "")
    branch_of = branch_of or (lambda cwd: "")
    links = {}

    def entry(key):
        return links.setdefault(key, {"jobs": [], "prs": []})

    for issue in issues or ():
        key = issue if isinstance(issue, str) else (issue or {}).get("key")
        if key:
            entry(key)
    branches = {}
    for job in jobs or ():
        jid = job["_id"]
        meta = (sidecar or {}).get(jid) or {}
        unlinks = {str(k).upper() for k in meta.get("jiraUnlinks") or []}
        found = {}
        for key in meta.get("jiraLinks") or []:
            found.setdefault(str(key).upper(), "manual")
        text = "%s\n%s" % (name_of(job, meta), job.get("intent") or "")
        for key in JIRA_KEY_RE.findall(text):
            found.setdefault(key, "name")
        cwd = job.get("cwd") or ""
        if cwd not in branches:
            branches[cwd] = branch_of(cwd) or ""
        for key in JIRA_KEY_RE.findall(branches[cwd]):
            found.setdefault(key, "branch")
        for key, source in found.items():
            if key in unlinks and source != "manual":
                continue
            entry(key)["jobs"].append((jid, source))
    seen = set()
    for kind in (prs or {}):
        for pr in (prs or {}).get(kind) or []:
            url = pr.get("url")
            if pr.get("is_issue") or not url or url in seen:
                continue
            seen.add(url)
            in_title = JIRA_KEY_RE.findall(pr.get("title") or "")
            found = {key: "title" for key in in_title}
            for key in JIRA_KEY_RE.findall(pr.get("head_ref") or ""):
                found.setdefault(key, "head_ref")
            for key, source in found.items():
                entry(key)["prs"].append((url, source))
    return links


def build_board(issues, config, hidden=(), filter_query="", pins=None, ghosts=None,
                now=None, hide_empty=True, hidden_keys=None, ghost_session=(),
                ghost_ttl_mins=None, links=None, sort_mode="rank", collapsed=(), identity=None,
                groups=()):
    group_of = jira_group_of(groups)
    pins = pins or {}
    ghosts = ghosts or {}
    current = set(pins.get("current") or [])
    active = set(pins.get("active") or [])
    pinned = set(pins.get("pinned") or [])
    watched = set(pins.get("watched") or [])
    collapsed = set(collapsed)
    by_col = {c["id"]: [] for c in config["columns"]}
    total = 0
    for issue in issues:
        if is_hidden(issue, hidden_keys):
            continue
        # ttl None = caller does not enforce keep-visible rules
        if (ghost_ttl_mins is not None and issue["key"] in ghosts
                and not ghost_visible(issue["key"], ghosts, ghost_session, ghost_ttl_mins,
                                      _now_value(now))):
            continue
        col = column_for(issue, config)
        if col not in by_col:
            col = "other" if "other" in by_col else config["columns"][-1]["id"]
        key = issue["key"]
        card = dict(issue)
        card["col"] = col
        card["tier"] = (
            3 if key in active else 2 if key in current else 1 if key in pinned else 0
        )
        card["ghost"] = ghosts.get(key) or None
        card["links"] = (links or {}).get(key)
        card["watched"] = key in watched
        card["group"] = (group_of.get(key) or {}).get("name") or ""
        card["group_id"] = (group_of.get(key) or {}).get("id") or ""
        card["mine"] = _is_mine(issue, identity) if (identity or {}).get("accountId") else True
        card["status_badge"] = issue.get("status", "") if col in ("blocked", "other") else ""
        if not filter_matches(card, filter_query, identity=identity, watched=watched):
            continue
        by_col[col].append(card)
        total += 1
    hidden = set(hidden)
    columns = []
    for col in config["columns"]:
        cards = sort_cards(by_col[col["id"]], sort_mode, now)
        is_collapsed = col["id"] in collapsed
        if col["id"] in hidden or (hide_empty and not cards and not is_collapsed):
            continue
        columns.append({
            "id": col["id"], "title": col["title"], "cards": cards, "collapsed": is_collapsed,
        })
    ticket_groups = []
    if sort_mode == "group":
        for group in sorted(groups, key=lambda g: g["name"].lower()):
            gid = group["id"]
            members = [c for col in columns for c in col["cards"] if c["group_id"] == gid]
            if not members:
                continue
            members.sort(key=lambda c: -(c.get("tier") or 0))
            for card in members:
                card["in_group_section"] = True
            ticket_groups.append({
                "id": gid, "pref_id": "group/" + gid, "name": group["name"], "cards": members,
                "collapsed": ("group/" + gid) in collapsed,
            })
    return {
        "columns": columns,
        "counts": {cid: len(cards) for cid, cards in by_col.items()},
        "total": total,
        "ticket_groups": ticket_groups,
    }


# ── Card rendering ──────────────────────────────────────────────────────────

def cell_width(ch):
    if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def text_width(text):
    return sum(cell_width(ch) for ch in text)


def fit(text, width):
    """Truncate to `width` cells with an ellipsis, then pad to exactly `width`."""
    if width <= 0:
        return ""
    if text_width(text) > width:
        out, used = "", 0
        for ch in text:
            w = cell_width(ch)
            if used + w > width - 1:
                break
            out += ch
            used += w
        text = out + "…"
    return text + " " * (width - text_width(text))


class FooterHint(NamedTuple):
    key: str
    label: str
    short: str = ""


def footer_hints_text(hints, width, tail=FooterHint("?", "help"), long_from=100, sep="  "):
    """Longest prefix of `hints` that fits beside the always-present `tail`."""
    def render(hint):
        label = hint.short if hint.short and width < long_from else hint.label
        return "%s=%s" % (hint.key, label)

    tail_text = render(tail)
    parts = []
    for hint in hints:
        candidate = " " + sep.join(parts + [render(hint), tail_text])
        if text_width(candidate) > width:
            break
        parts.append(render(hint))
    text = " " + sep.join(parts + [tail_text])
    if text_width(text) > width:
        return fit(" " + tail_text, width).rstrip() if width > 0 else ""
    return text


def _ghost_label(ghost):
    to = (ghost.get("to") or "").strip()
    if to:
        return to
    return "resolved" if ghost.get("reason") == "resolved" else "unassigned"


def is_stale(card, now, stale_days=JIRA_STALE_DAYS):
    if not stale_days or card.get("col") not in ("progress", "review"):
        return False
    updated = parse_jira_time(card.get("updated"))
    return updated is not None and _now_value(now) - updated >= stale_days * 86400


def age_tone(updated, now, stale=False):
    if stale:
        return "age.stale"
    then = parse_jira_time(updated)
    if then is None:
        return ""
    age = _now_value(now) - then
    if age < 2 * 86400:
        return "age.fresh"
    return "age.old" if age > 7 * 86400 else ""


def _pr_tone(label):
    for glyph, tone in PR_GLYPH_TONES:
        if glyph in label:
            return tone
    return ""


def implement_job_name(issue):
    return ("Implement %s: %s" % (issue["key"], issue.get("summary", "")))[:60]


def implement_prompt(issue, pr_labels, skills=()):
    key = issue["key"]
    head = ("[%s] /implement-ticket %s" % (key, key) if "implement-ticket" in skills
            else "[%s] Implement %s: %s" % (key, key, issue.get("summary", "")))
    return "\n".join([
        head,
        "",
        "Jira: %s" % issue.get("url", ""),
        "Status: %s · Priority: %s · Type: %s" % (
            issue.get("status", ""), issue.get("priority", ""), issue.get("type", "")),
        "Linked PRs: %s" % (", ".join(pr_labels) if pr_labels else "none"),
        "",
        "## Description",
        (issue.get("description") or "").strip() or "(no description)",
    ])


def _merge_segments(segments):
    out = []
    for text, tone in segments:
        if not text:
            continue
        if out and out[-1][1] == tone:
            out[-1] = (out[-1][0] + text, tone)
        else:
            out.append((text, tone))
    return out


def _fit_segments(segments, width):
    """Segment twin of fit(): truncate with an ellipsis, then pad to exactly `width`."""
    if width <= 0:
        return []
    if sum(text_width(t) for t, _ in segments) <= width:
        used = sum(text_width(t) for t, _ in segments)
        return segments + [(" " * (width - used), "")]
    out, used, tone = [], 0, ""
    for text, seg_tone in segments:
        chunk = ""
        done = False
        for ch in text:
            w = cell_width(ch)
            if used + w > width - 1:
                done = True
                break
            chunk += ch
            used += w
        if chunk:
            out.append((chunk, seg_tone))
            tone = seg_tone
        if done:
            break
    out.append(("…", tone))
    used += 1
    return out + [(" " * (width - used), "")]


class Group(NamedTuple):
    id: str
    pref_id: str
    title: str
    cards: list
    folded: bool
    facts: tuple
    tier_count: int


class Row(NamedTuple):
    kind: str
    group: Group
    card: dict | None
    index: int


class RowLayout(NamedTuple):
    width: int
    key_w: int
    key_x: int
    summary_x: int
    summary_w: int
    type_x: int | None
    prio_x: int | None
    tp_merged: bool
    age_x: int | None
    links_x: int | None
    links_w: int
    compact_links: bool
    prio_w: int
    reporter_x: int | None
    filed_x: int | None
    meta_inline: bool


class SummarySplit(NamedTuple):
    segments: list
    remainder: str


MK_W = 3
AGE_W = 5
MIN_REMAINDER_W = 8
JIRA_META_INLINE_MIN = 130
PRIO_NAME_W = 10
REPORTER_W = 10
FILED_W = AGE_W
COMPACT_LINKS_W = 8


def _make_group(gid, pref_id, title, cards, folded, now, stale_days):
    facts = []
    if pref_id == "progress":
        stale = sum(1 for c in cards if is_stale(c, now, stale_days))
        if stale:
            facts.append("%d stale" % stale)
    elif pref_id == "review":
        no_pr = sum(1 for c in cards if not (c.get("links") or {}).get("prs"))
        if no_pr:
            facts.append("%d no PR" % no_pr)
    return Group(gid, pref_id, title, cards, folded, tuple(facts),
                 sum(1 for c in cards if c.get("tier", 0) > 0))


def build_groups(board, now=None, stale_days=JIRA_STALE_DAYS):
    now = _now_value(now)
    groups = []
    for tg in board.get("ticket_groups") or []:
        groups.append(_make_group(tg["pref_id"], tg["pref_id"], "▣ " + tg["name"], tg["cards"],
                                  bool(tg.get("collapsed")), now, stale_days))
    for col in board["columns"]:
        cards = [c for c in col["cards"] if not c.get("in_group_section")]
        if not cards:
            continue
        folded = bool(col.get("collapsed"))
        if col["id"] != "other":
            groups.append(_make_group(col["id"], col["id"], col["title"], cards, folded,
                                      now, stale_days))
            continue
        by_status = {}
        for card in cards:
            by_status.setdefault(card.get("status") or col["title"], []).append(card)
        for status, members in sorted(by_status.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            groups.append(_make_group("other/" + status, "other", status, members, folded,
                                      now, stale_days))
    return groups


def flatten_rows(groups):
    rows = []
    for group in groups:
        rows.append(Row("header", group, None, 0))
        if not group.folded:
            rows.extend(Row("ticket", group, card, i) for i, card in enumerate(group.cards))
    return rows


def row_layout(width, key_w):
    key_x = 4
    summary_x = key_x + key_w + 2
    right = width - 1
    if width >= JIRA_META_INLINE_MIN:
        links_w = 16
        links_x = right - links_w
        age_x = links_x - 7
        filed_x = age_x - 7
        reporter_x = filed_x - (REPORTER_W + 2)
        prio_x = reporter_x - (PRIO_NAME_W + 2)
        type_x = prio_x - 2
        return RowLayout(width, key_w, key_x, summary_x, type_x - 1 - summary_x, type_x, prio_x,
                         False, age_x, links_x, links_w, False, PRIO_NAME_W, reporter_x,
                         filed_x, True)
    if width >= 72:
        links_w = 16 if width >= 100 else 14
        links_x = right - links_w
        age_x = links_x - 7
        prio_x = age_x - 4
        type_x = prio_x - 2
        return RowLayout(width, key_w, key_x, summary_x, type_x - 1 - summary_x, type_x, prio_x,
                         False, age_x, links_x, links_w, False, 3, None, None, False)
    if width >= 56:
        links_x = right - COMPACT_LINKS_W
        age_x = links_x - 6
        type_x = age_x - 5
        return RowLayout(width, key_w, key_x, summary_x, type_x - 1 - summary_x, type_x, type_x,
                         True, age_x, links_x, COMPACT_LINKS_W, True, 3, None, None, False)
    links_x = right - COMPACT_LINKS_W
    return RowLayout(width, key_w, key_x, summary_x, max(0, links_x - 2 - summary_x), None, None,
                     False, None, links_x, COMPACT_LINKS_W, True, 3, None, None, False)


def _ci_glyph(label):
    return next((glyph for glyph, _tone in PR_GLYPH_TONES if glyph in label), "")


def links_cell(links, width):
    links = links or {}
    prs = links.get("prs") or []
    jobs = links.get("jobs", 0)
    jobs_part = None
    if jobs > 0:
        blocked = links.get("blocked", 0) > 0
        jobs_part = ("⚙%d%s" % (jobs, "!" if blocked else ""), "blocked" if blocked else "")
    parts = []
    if prs:
        label = prs[0][0]
        tone = _pr_tone(label)
        if width <= COMPACT_LINKS_W:
            parts.append(("PR" + _ci_glyph(label), tone))
        else:
            room = width - (text_width(jobs_part[0]) + 1 if jobs_part else 0)
            parts.append((fit(label, room).rstrip() if text_width(label) > room else label, tone))
    if jobs_part:
        parts.append(((" " if parts else "") + jobs_part[0], jobs_part[1]))
    return _fit_segments(parts, width)


def _truncate_cells(text, width):
    """(shown with ellipsis, rest of text) when `text` exceeds `width` cells."""
    if text_width(text) <= width:
        return text, ""
    out, used = "", 0
    for ch in text:
        w = cell_width(ch)
        if used + w > width - 1:
            break
        out += ch
        used += w
    return out + "…", text[len(out):]


def _wrap_cut(text, room):
    """Index of the last space that leaves `text[:index]` within `room` cells, or None."""
    cut = None
    used = 0
    for i, ch in enumerate(text):
        if ch == " " and i > 0:
            cut = i
        used += cell_width(ch)
        if used > room:
            break
    else:
        return None
    return cut


def summary_split(card, width, wrap=False):
    summary = card.get("summary", "")
    ghost = card.get("ghost")
    mandatory = []
    if ghost:
        mandatory.append((" ↷ " + first_name(_ghost_label(ghost)), "ghost"))
    if card.get("watched") and not card.get("mine"):
        who = first_name((card.get("assignee") or {}).get("displayName")) or "unassigned"
        mandatory.append((" @" + who, "watch"))
    if card.get("group") and not card.get("in_group_section"):
        mandatory.append((" ▣ " + _truncate_cells(card["group"], GROUP_TAG_W)[0], "muted"))
    room = max(0, width - sum(text_width(t) for t, _ in mandatory))
    shown, remainder = _truncate_cells(summary, room)
    if wrap and remainder:
        cut = _wrap_cut(summary, room)
        if cut:
            shown, remainder = summary[:cut].rstrip(), summary[cut:].lstrip()
    segments = [(shown, "")] + mandatory
    used = text_width(shown) + sum(text_width(t) for t, _ in mandatory)
    if (not remainder and card.get("status")
            and (card.get("in_group_section") or card.get("col") == "blocked")):
        text = " · " + card["status"]
        if used + text_width(text) <= width:
            segments.append((text, "muted"))
    return SummarySplit(_fit_segments(segments, width), remainder)


def _dimmed(segments):
    return [(text, "ghost" if text.strip() else tone) for text, tone in segments]


def row_segments(row, layout, selected=False, now=None, stale_days=JIRA_STALE_DAYS, wrap=False):
    now = _now_value(now)
    card = row.card
    ghost = bool(card.get("ghost"))
    tier = card.get("tier")
    mark = "⭐" if tier == 3 else "🔥" if tier == 2 else "📌" if tier == 1 else "  "
    cells = [
        (0, [(mark + ("●" if selected else " "), "")], MK_W),
        (layout.key_x, [(card.get("key", ""),
                         "ghost" if ghost else PRIORITY_TONE.get(card.get("priority"), ""))],
         layout.key_w),
        (layout.summary_x, summary_split(card, layout.summary_w, wrap).segments, layout.summary_w),
    ]
    glyph = ROW_TYPE_GLYPH.get(card.get("type"), "")
    prio_text, prio_tone = (
        ("⚑", "blocked") if card.get("flagged")
        else (PRIORITY_MARK.get(card.get("priority"), ""),
              PRIORITY_MARK_TONE.get(card.get("priority"), "")))
    if layout.tp_merged:
        cells.append((layout.type_x, [(glyph, ""), (prio_text, prio_tone)], 4))
    elif layout.type_x is not None:
        if layout.meta_inline:
            name = card.get("priority") or ""
            prio_text, prio_tone = (
                (fit("⚑ " + name, PRIO_NAME_W), "blocked") if card.get("flagged")
                else (name, PRIORITY_MARK_TONE.get(card.get("priority"), "")))
            reporter = first_name((card.get("reporter") or {}).get("displayName"))
            cells.append((layout.reporter_x, [(fit(reporter, REPORTER_W), "")], REPORTER_W))
            filed = age_text(card.get("created"), now)
            cells.append((layout.filed_x, [(" " * (FILED_W - text_width(filed)), ""),
                                           (filed, "muted")], FILED_W))
        cells.append((layout.type_x, [(glyph or " ", "")], 1))
        cells.append((layout.prio_x, [(prio_text, prio_tone)], layout.prio_w))
    if layout.age_x is not None:
        stale = is_stale(card, now, stale_days)
        age = age_text(card.get("updated"), now)
        text = ("◷" if stale else "") + age
        cells.append((layout.age_x, [(" " * (AGE_W - text_width(text)), ""),
                                     (text, age_tone(card.get("updated"), now, stale))], AGE_W))
    cells.append((layout.links_x, links_cell(card.get("links"), layout.links_w),
                  layout.links_w))
    out, pos = [], 0
    for x, segments, cw in sorted(cells, key=lambda c: c[0]):
        if x > pos:
            out.append((" " * (x - pos), ""))
        out.extend(_fit_segments(segments, cw))
        pos = x + cw
    out.append((" " * max(0, layout.width - 1 - pos), ""))
    out = _merge_segments(out)
    return _merge_segments(_dimmed(out)) if ghost else out


def header_segments(group, width):
    segments = [("▸ " if group.folded else "▾ ", ""), (group.title, "emphasis"),
                (" (%d)" % len(group.cards), "")]
    for fact in group.facts:
        segments.append(("  · " + fact, "muted"))
    if group.folded and group.tier_count:
        segments.append(("  🔥 %d" % group.tier_count, ""))
    return _merge_segments(_fit_segments(segments, width - 1))


def line2_segments(card, layout, remainder="", now=None):
    now = _now_value(now)
    meta = []
    if not layout.meta_inline:
        reporter = (card.get("reporter") or {}).get("displayName")
        meta.extend(part for part in (
            card.get("priority"), reporter, rel_text("filed", card.get("created"), now),
            rel_text("updated", card.get("updated"), now) if layout.age_x is None else "",
        ) if part)
    sprint = card.get("sprint")
    if sprint and sprint.get("name"):
        meta.append(sprint["name"])
    if card.get("labels"):
        meta.append(", ".join(card["labels"]))
    if card.get("parent"):
        meta.append("↑ " + card["parent"]["key"])
    room = layout.width - 1 - layout.summary_x
    meta_text = " · ".join(meta)
    text = meta_text
    if remainder:
        if meta:
            keep = room - text_width(" · " + meta_text)
            remainder = _truncate_cells(remainder, keep)[0] if keep >= MIN_REMAINDER_W else ""
        text = remainder + (" · " if remainder and meta else "") + meta_text
    return _merge_segments([(" " * layout.summary_x, "")] + _fit_segments([(text, "muted")], room))


def _osc8(url, text):
    return "\x1b]8;;%s\x1b\\%s\x1b]8;;\x1b\\" % (url, text)


def ansi(text, tone):
    if text and tone in TONE_ANSI:
        return "\x1b[%sm%s\x1b[0m" % (TONE_ANSI[tone], text)
    return text


_ansi = ansi


def _summary_need(card):
    need = text_width(card.get("summary", ""))
    if card.get("ghost"):
        need += text_width(" ↷ " + first_name(_ghost_label(card["ghost"])))
    if card.get("watched") and not card.get("mine"):
        who = first_name((card.get("assignee") or {}).get("displayName")) or "unassigned"
        need += text_width(" @" + who)
    if card.get("group") and not card.get("in_group_section"):
        need += text_width(" ▣ " + _truncate_cells(card["group"], GROUP_TAG_W)[0])
    if card.get("status") and (card.get("in_group_section") or card.get("col") == "blocked"):
        need += text_width(" · " + card["status"])
    return need


def _unlimited_layout(cards, key_w):
    need = max((_summary_need(c) for c in cards), default=0)
    probe = row_layout(JIRA_META_INLINE_MIN, key_w)
    extra = probe.width - probe.summary_x - probe.summary_w
    width = max(JIRA_META_INLINE_MIN, probe.summary_x + need + extra)
    layout = row_layout(width, key_w)
    assert layout.summary_w >= need
    return layout


def _rstrip_segments(segments):
    segments = list(segments)
    while segments and not segments[-1][0].strip():
        segments.pop()
    if segments:
        segments[-1] = (segments[-1][0].rstrip(), segments[-1][1])
    return segments


def format_list_plain(groups, key_w, width=None, hyperlinks=False, ansi=False, now=None,
                      stale_days=JIRA_STALE_DAYS):
    paint = _ansi if ansi else (lambda text, tone: text)
    now = _now_value(now)
    layout = (row_layout(width, key_w) if width
              else _unlimited_layout([c for g in groups for c in g.cards], key_w))
    sections = []
    for group in groups:
        head = "## %s (%d)" % (group.title, len(group.cards))
        facts = "".join("  · " + fact for fact in group.facts)
        rows = [head + paint(facts, "muted") if facts else head]
        for i, card in enumerate(group.cards):
            segs = row_segments(Row("ticket", group, card, i), layout, False, now, stale_days,
                                wrap=not layout.meta_inline)
            if hyperlinks:
                for n, (text, tone) in enumerate(segs):
                    if card["key"] in text:
                        segs[n] = (text.replace(card["key"], _osc8(card.get("url", ""), card["key"]), 1), tone)
                        break
            rows.append("".join(paint(text, tone) for text, tone in _rstrip_segments(segs)))
            if not layout.meta_inline:
                remainder = summary_split(card, layout.summary_w, True).remainder
                line2 = _rstrip_segments(line2_segments(card, layout, remainder, now))
                if "".join(t for t, _ in line2).strip():
                    rows.append("".join(paint(text, tone) for text, tone in line2))
        sections.append("\n".join(rows))
    return "\n\n".join(sections)


# ── Cache ───────────────────────────────────────────────────────────────────

def fresh_cache(base_url=None):
    return {
        "version": 1,
        "base_url": base_url or jira_base_url(),
        "identity": {},
        "jql": "",
        "full_synced_at": "",
        "synced_at": "",
        "issues": {},
        "ghosts": {},
        "hidden": {},
        "sprints": {},
        "editmeta": {},
        "comments": {},
        "assignees_recent": [],
        "error": None,
    }


def load_jira_cache(path=None):
    try:
        data = json.loads(Path(path or jira_cache_path()).read_text())
    except (OSError, ValueError):
        return fresh_cache()
    if not isinstance(data, dict) or not isinstance(data.get("issues"), dict):
        return fresh_cache()
    cache = fresh_cache()
    for key, value in data.items():
        cache[key] = value
    return cache


def save_jira_cache(cache, path=None):
    target = Path(path or jira_cache_path())
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cache, indent=2))
        os.replace(tmp, target)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def load_jira_pins(jobs_dir):
    pins = {"pinned": [], "current": [], "active": [], "watched": []}
    try:
        data = json.loads((Path(jobs_dir) / "jira-pins.json").read_text())
    except (OSError, ValueError):
        return pins
    if not isinstance(data, dict):
        return pins
    for name in list(pins):
        value = data.get(name)
        if isinstance(value, list):
            pins[name] = [v for v in value if isinstance(v, str)]
    seen = data.get("seen")
    if isinstance(seen, dict):
        seen = {k: v for k, v in seen.items() if isinstance(k, str) and isinstance(v, str)}
        if seen:
            pins["seen"] = seen
    return pins


def save_jira_pins(jobs_dir, pins):
    target = Path(jobs_dir) / "jira-pins.json"
    tmp = target.with_name(target.name + ".tmp")
    data = {
        name: list(pins.get(name) or [])
        for name in ("pinned", "current", "active", "watched")
    }
    data["seen"] = dict(pins.get("seen") or {})
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, target)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def load_jira_groups(jobs_dir):
    try:
        data = json.loads((Path(jobs_dir) / "jira-groups.json").read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    groups, seen = [], set()
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("keys"), list):
            continue
        gid, name = entry.get("id"), entry.get("name")
        if not (isinstance(gid, str) and gid and isinstance(name, str) and name):
            continue
        keys = []
        for key in entry["keys"]:
            if isinstance(key, str) and key not in seen:
                seen.add(key)
                keys.append(key)
        groups.append({**entry, "keys": keys})
    return groups


def save_jira_groups(jobs_dir, groups):
    target = Path(jobs_dir) / "jira-groups.json"
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(list(groups), indent=2))
        os.replace(tmp, target)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def new_jira_group(name, keys, now=None):
    return {
        "id": uuid.uuid4().hex[:8],
        "name": name,
        "created": iso_utc(_now_value(now)),
        "keys": list(dict.fromkeys(keys)),
    }


def prune_empty_jira_groups(groups):
    kept = [g for g in groups if g.get("keys")]
    kept_ids = {g["id"] for g in kept}
    return kept, [g["id"] for g in groups if g["id"] not in kept_ids]


def jira_group_of(groups):
    return {key: g for g in reversed(list(groups)) for key in g.get("keys") or ()}


def pin_tier(pins, key):
    if key in (pins.get("active") or []):
        return 3
    if key in (pins.get("current") or []):
        return 2
    return 1 if key in (pins.get("pinned") or []) else 0


def prune_jira_pins(pins, cache, now, days=JIRA_PINS_PRUNE_DAYS):
    now = _now_value(now)
    lists = ("pinned", "current", "active", "watched")
    out = {name: list(pins.get(name) or []) for name in lists}
    seen = dict(pins.get("seen") or {})
    issues = (cache or {}).get("issues") or {}
    listed = {key for name in lists for key in out[name]}
    dropped = []
    for key in sorted(listed):
        if key in issues or key not in seen:
            seen[key] = iso_utc(now)
            continue
        last = parse_jira_time(seen[key])
        if last is None or now - last > days * 86400:
            for name in lists:
                out[name] = [k for k in out[name] if k != key]
            seen.pop(key, None)
            dropped.append(key)
    out["seen"] = {k: v for k, v in seen.items() if k in listed and k not in dropped}
    return out, dropped


# ── Sync ────────────────────────────────────────────────────────────────────

_JQL_ORDER = " ORDER BY Rank ASC"


def _who_clause(keys):
    keys = list(keys)
    if keys:
        return "(assignee = currentUser() OR key in (%s))" % ", ".join(keys)
    return "(assignee = currentUser())"


def base_jql(watched=(), done_days=JIRA_DONE_DAYS):
    if done_days:
        window = "(resolution = Unresolved OR resolutiondate >= -%dd)" % done_days
    else:
        window = "resolution = Unresolved"
    return "%s AND %s%s" % (_who_clause(watched), window, _JQL_ORDER)


def incremental_jql(cached_keys, since_epoch, now, watched=()):
    keys = list(dict.fromkeys(list(cached_keys) + list(watched)))
    minutes = max(1, math.ceil((now - since_epoch) / 60) + 2)
    return "%s AND updated >= -%dm%s" % (_who_clause(keys), minutes, _JQL_ORDER)


def plan_sync(cache, now, visible, refresh_secs=None, offtab_secs=None, full_secs=None):
    error = cache.get("error") or {}
    if error.get("kind") == "auth":
        return None
    retry_at = parse_jira_time(error.get("retry_at"))
    if retry_at is not None and retry_at > now:
        return None
    full_secs = jira_full_sync_secs() if full_secs is None else full_secs
    full_at = parse_jira_time(cache.get("full_synced_at"))
    if full_at is None or (full_secs and now - full_at >= full_secs):
        return "full"
    if visible:
        interval = jira_refresh_secs() if refresh_secs is None else refresh_secs
    else:
        interval = jira_offtab_refresh_secs() if offtab_secs is None else offtab_secs
    if not interval:
        return None
    synced_at = parse_jira_time(cache.get("synced_at"))
    if synced_at is None or now - synced_at >= interval:
        return "incremental"
    return None


def record_sync_error(cache, kind, msg, now, retry_after=None):
    previous = cache.get("error") or {}
    retry_at = None
    backoff = 0
    if kind == "rate":
        retry_at = iso_utc(now + (retry_after or JIRA_RETRY_AFTER_DEFAULT))
    elif kind == "net":
        if previous.get("kind") == "net" and previous.get("backoff_secs"):
            backoff = min(previous["backoff_secs"] * 2, JIRA_BACKOFF_MAX_SECS)
        else:
            backoff = JIRA_BACKOFF_MIN_SECS
        retry_at = iso_utc(now + backoff)
    cache["error"] = {
        "kind": kind, "msg": msg, "at": iso_utc(now),
        "retry_at": retry_at, "backoff_secs": backoff,
    }
    return cache


def _is_mine(issue, identity):
    return (issue.get("assignee") or {}).get("accountId") == identity.get("accountId")


def issue_active_sprint(issue):
    sprint = (issue or {}).get("sprint") or {}
    if sprint.get("state") != "active":
        return None
    return {"id": sprint.get("id"), "name": sprint.get("name", "")}


def sibling_active_sprint(issues, project, exclude_key=None):
    for key, issue in issues.items():
        if key == exclude_key or issue.get("project") != project:
            continue
        sprint = issue_active_sprint(issue)
        if sprint:
            return sprint
    return None


def cached_sprint(cache, project, now):
    entry = (cache.get("sprints") or {}).get(project)
    fetched = parse_jira_time((entry or {}).get("fetched_at"))
    if fetched is None or fetched + JIRA_SPRINT_CACHE_SECS <= _now_value(now):
        return False, None
    if entry.get("id") is None:
        return True, None
    return True, {"id": entry["id"], "name": entry.get("name", "")}


def remember_sprint(cache, project, sprint, now):
    cache.setdefault("sprints", {})[project] = {
        "fetched_at": iso_utc(_now_value(now)),
        "id": sprint["id"] if sprint else None,
        "name": sprint["name"] if sprint else "",
    }


def column_id_for_status(status, config):
    wanted = (status or "").strip().lower()
    for col in config["columns"]:
        if wanted in [str(s).strip().lower() for s in col.get("statuses") or []]:
            return col["id"]
    return None


def notifications_for(before, after, keys):
    out = []
    for key in sorted(set(keys)):
        old, new = before.get(key), after.get(key)
        if not old or not new:
            continue
        parts = []
        if old.get("status") != new.get("status"):
            parts.append("%s → %s" % (old.get("status"), new.get("status")))
        old_id = (old.get("assignee") or {}).get("accountId")
        new_assignee = new.get("assignee")
        if old_id != (new_assignee or {}).get("accountId"):
            parts.append("assigned to " + (new_assignee.get("displayName") or "unknown")
                         if new_assignee else "unassigned")
        if parts:
            out.append((key, " · ".join(parts)))
    return out


def notification_title(key, text):
    if " → " in text:
        return "%s → %s" % (key, text.split(" → ", 1)[1].split(" · ", 1)[0])
    return "%s %s" % (key, text)


def throttle_notifications(items, sent, now, window=JIRA_NOTIFY_WINDOW_SECS):
    sent = dict(sent)
    deliver = []
    for key, text in items:
        if key in sent and now - sent[key] < window:
            continue
        deliver.append((key, text))
        sent[key] = now
    return deliver, sent


def stale_ghost_keys(cache, ttl_mins, now):
    ghosts = cache.get("ghosts") or {}
    return sorted(k for k in ghosts if not ghost_visible(k, ghosts, (), ttl_mins, now))


def stale_hidden_keys(cache, now, days=JIRA_HIDDEN_PRUNE_DAYS):
    out = []
    for key, stamp in (cache.get("hidden") or {}).items():
        at = parse_jira_time(stamp)
        if at is None or at < now - days * 86400:
            out.append(key)
    return sorted(out)


def prune_cache_keys(cache, ghost_keys, hidden_keys, watched=(), protected=()):
    keep = set(watched) | set(protected)
    identity = cache.get("identity") or {}
    issues = cache.get("issues") or {}
    for key in ghost_keys:
        if (cache.get("ghosts") or {}).pop(key, None) is None:
            continue
        issue = issues.get(key)
        if issue and key not in keep and not _is_mine(issue, identity):
            del issues[key]
    for key in hidden_keys:
        (cache.get("hidden") or {}).pop(key, None)
    return cache


def merge_sync(cache, issues, identity, kind, now, watched=(), protected=(), session=(),
               ttl_mins=None, done_days=None):
    watched = set(watched)
    never_ghost = watched | set(protected)
    identity = identity or cache.get("identity") or {}
    cache["identity"] = identity
    stamp = iso_utc(now)
    ghosts = cache.setdefault("ghosts", {})
    old = cache.get("issues") or {}
    new_ghosts = []
    can_judge = bool(identity.get("accountId"))
    if kind == "full":
        merged = {i["key"]: i for i in issues}
        for key, issue in old.items():
            if key in merged:
                continue
            keep_ghost = key in ghosts and ghost_visible(key, ghosts, session, ttl_mins, now)
            if not (_is_mine(issue, identity) or key in never_ghost or keep_ghost):
                continue
            merged[key] = issue
            if key not in ghosts:
                reason = "resolved" if issue.get("resolved") else "reassigned"
                ghosts[key] = {"reason": reason, "to": "", "at": stamp}
                new_ghosts.append(key)
        fetched = {i["key"] for i in issues}
        for key in list(ghosts):
            if key in fetched or key not in merged:
                del ghosts[key]
        cache["issues"] = merged
        cache["full_synced_at"] = stamp
    else:
        merged = dict(old)
        for issue in issues:
            key = issue["key"]
            merged[key] = issue
            if can_judge and not _is_mine(issue, identity) and key not in never_ghost:
                if key not in ghosts:
                    new_ghosts.append(key)
                    ghosts[key] = {
                        "reason": "reassigned",
                        "to": (issue.get("assignee") or {}).get("displayName") or "unassigned",
                        "at": stamp,
                    }
            else:
                ghosts.pop(key, None)
        cache["issues"] = merged
    cache["synced_at"] = stamp
    cache["jql"] = base_jql(watched, jira_done_days() if done_days is None else done_days)
    cache["error"] = None
    prune_hidden(cache)
    return cache, new_ghosts


def _status_error(status, client, now):
    kind = error_kind(status)
    if kind == "auth":
        return {"kind": "auth", "msg": "%d - check JIRA_API_TOKEN" % status, "retry_after": None}
    if kind == "rate":
        return _rate_error(client, now)
    return {"kind": "net", "msg": "HTTP %d" % status, "retry_after": None}


def _rate_error(client, now):
    wait = max(1, math.ceil((client.retry_at or now + JIRA_RETRY_AFTER_DEFAULT) - now))
    return {"kind": "rate", "msg": "rate limited", "retry_after": wait}


def perform_sync(client, cache, kind, config, now=time.time, done_days=None, watched=()):
    t = _now_value(now)
    identity = cache.get("identity") or {}
    result = {"kind": kind, "ok": False, "issues": [], "identity": identity, "error": None}
    verified = False
    try:
        if not identity.get("accountId"):
            status, identity = client.myself()
            if identity is None:
                result["error"] = _status_error(status, client, t)
                return result
            result["identity"] = identity
            verified = True
        since = parse_jira_time(cache.get("synced_at"))
        if kind == "incremental" and since is not None:
            jql = incremental_jql(list(cache.get("issues") or {}), since, t, watched)
        else:
            kind = result["kind"] = "full"
            jql = base_jql(watched, jira_done_days() if done_days is None else done_days)
        status, raw_issues, _ = client.search(jql, jira_fields(config.get("field_ids")))
    except JiraError as exc:
        result["error"] = {"kind": "net", "msg": exc.msg, "retry_after": None}
        return result
    if status != 200:
        result["error"] = _status_error(status, client, t)
        return result
    if client.search_incomplete:
        result["error"] = _rate_error(client, t)
        return result
    # search/jql answers a rejected token as anonymous (200, no issues); re-verify
    # before an empty full result can ghost the whole board
    if kind == "full" and not raw_issues and not verified:
        try:
            status, identity = client.myself()
        except JiraError as exc:
            result["error"] = {"kind": "net", "msg": exc.msg, "retry_after": None}
            return result
        if identity is None:
            result["error"] = _status_error(status, client, t)
            return result
        result["identity"] = identity
    field_ids = config.get("field_ids")
    result["issues"] = [
        normalize_issue(raw, field_ids, client.base_url, t) for raw in raw_issues
    ]
    result["ok"] = True
    if client.retry_at is not None and client.retry_at > t:
        result["retry_after"] = max(1, math.ceil(client.retry_at - t))
    return result


def apply_sync_result(cache, result, now, watched=(), protected=(), session=(),
                      ttl_mins=None, done_days=None):
    new_ghosts = []
    if result.get("ok"):
        cache, new_ghosts = merge_sync(
            cache, result["issues"], result.get("identity"), result["kind"], now, watched,
            protected, session, ttl_mins, done_days,
        )
        summary = "Jira synced — %d tickets" % len(cache["issues"])
        if result.get("retry_after"):
            record_sync_error(cache, "rate", "rate limited", now, result["retry_after"])
    else:
        err = result.get("error") or {"kind": "net", "msg": "sync failed", "retry_after": None}
        record_sync_error(cache, err["kind"], err["msg"], now, err.get("retry_after"))
        if err["kind"] == "rate":
            summary = "jira: rate limited, retry in %ds" % (err.get("retry_after") or JIRA_RETRY_AFTER_DEFAULT)
        else:
            summary = "jira: " + err["msg"]
    save_jira_cache(cache)
    return cache, new_ghosts, summary


def _transport_reason(msg):
    reason = re.sub(r"^\[Errno \d+\]\s*", "", str(msg or "")).strip()
    return reason[:1].lower() + reason[1:]


def error_status_text(cache_error, now):
    if not cache_error:
        return ""
    kind = cache_error.get("kind")
    msg = cache_error.get("msg", "")
    if kind == "auth":
        status = re.match(r"\d+", msg)
        return "jira: %s — check JIRA_API_TOKEN  (Enter=set credentials · r=retry)" % (
            status.group(0) if status else "401")
    if kind == "rate":
        retry_at = parse_jira_time(cache_error.get("retry_at"))
        wait = max(0, math.ceil(retry_at - now)) if retry_at is not None else 0
        return "jira: rate limited — retry in %ds" % wait
    if kind == "net" and not msg.startswith("HTTP "):
        return "jira: Jira unreachable (%s)  (r=retry)" % _transport_reason(msg)
    return "jira: %s  (r=retry)" % msg


def backoff_seconds(cache_error, now):
    """Seconds until auto-sync resumes after an error, 0 when not backing off."""
    retry_at = parse_jira_time((cache_error or {}).get("retry_at"))
    return max(0, math.ceil(retry_at - now)) if retry_at is not None and retry_at > now else 0


class JiraState:
    def __init__(self, cache, columns, hidden=(), collapsed=(), pins=None, client=None,
                 groups=()):
        self.groups = list(groups)
        self.cache = cache
        self.columns = columns
        self.hidden = set(hidden)
        self.collapsed = set(collapsed)
        self.pins = pins or {"pinned": [], "current": [], "watched": []}
        self.client = client
