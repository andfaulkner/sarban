"""Scripted in-process Jira for the sb agents tests (shared helper, not a suite).

FakeJira plugs into JiraClient as its `opener`, or runs as a real http.server
on 127.0.0.1 via serve() for the tests that need an actual socket.
"""

import io
import json
import threading
import time
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIELD_IDS_DEFAULT = {
    "flagged": "customfield_10100",
    "sprint": "customfield_10105",
    "feature_flag": "customfield_12021",
}

TRANSITIONS_FIXTURE = Path(__file__).parent / "fixtures" / "jira-transitions-paym.json"

EDITMETA_FIXTURE = Path(__file__).parent / "fixtures" / "jira-editmeta-paym.json"

ME = {
    "accountId": "712020:me",
    "displayName": "Test User",
    "emailAddress": "me@example.com",
}
OTHER = {"accountId": "712020:other", "displayName": "Jane Doe"}


def default_transitions():
    return json.loads(TRANSITIONS_FIXTURE.read_text())["transitions"]


def default_editmeta():
    return json.loads(EDITMETA_FIXTURE.read_text())["fields"]


DEFAULT_USERS = [
    ME,
    dict(OTHER, emailAddress="jane@example.com"),
    {"accountId": "712020:bob", "displayName": "Bob Stone", "emailAddress": "bob@example.com"},
]


def _person(person):
    if person is None:
        return None
    return {k: v for k, v in person.items() if k != "emailAddress"}


def raw_issue(key, summary="A sample ticket", status="In Progress",
              status_category="indeterminate", issue_type="Task", priority="Major",
              assignee=ME, reporter=OTHER, labels=(),
              created="2026-10-01T09:00:00.000+0000",
              updated="2026-10-07T12:34:56.000+0000", resolved=None,
              project="PAYM", parent=None, description="", flagged=False,
              sprint=None, feature_flag="", field_ids=FIELD_IDS_DEFAULT, custom=None):
    fields = {
        "summary": summary,
        "status": {"name": status, "statusCategory": {"key": status_category}},
        "issuetype": {"name": issue_type},
        "priority": {"name": priority},
        "assignee": _person(assignee),
        "reporter": _person(reporter),
        "labels": list(labels),
        "created": created,
        "updated": updated,
        "resolutiondate": resolved,
        "project": {"key": project},
        "parent": None,
        "description": description,
        field_ids["flagged"]: [{"value": "Impediment", "id": "10000"}] if flagged else None,
        field_ids["sprint"]: sprint,
        field_ids["feature_flag"]: feature_flag or None,
    }
    fields.update(custom or {})
    if parent:
        fields["parent"] = {"key": parent[0], "fields": {"summary": parent[1]}}
    return {"id": str(abs(hash(key)) % 10 ** 6), "key": key, "fields": fields}


def raw_comment(cid, body, author=OTHER, created="2026-10-07T10:00:00.000+0000"):
    return {
        "id": str(cid), "author": author, "body": body,
        "created": created, "updated": created,
    }


def _now_stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S.000+0000", time.gmtime())


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status = status
        self.code = status
        self.headers = dict(headers or {})
        self._body = body

    def read(self):
        return self._body


class FakeJira:
    def __init__(self, issues=(), identity=ME, page_size=100, comments=None,
                 transitions=None, users=None, editmeta=None, boards=None, sprints=None):
        self.issues = list(issues)
        self.editmeta = default_editmeta() if editmeta is None else editmeta
        self.transitions = default_transitions() if transitions is None else transitions
        self.users = [dict(u) for u in (DEFAULT_USERS if users is None else users)]
        self.comments = {k: list(v) for k, v in (comments or {}).items()}
        self._next_comment_id = 1000
        self.boards = {"PAYM": 7} if boards is None else dict(boards)
        self.sprints = ({7: [{"id": 1234, "name": "PAYM 2026-20", "state": "active"}]}
                        if sprints is None else {k: list(v) for k, v in sprints.items()})
        self.sprint_adds = []
        self.identity = identity
        self.page_size = page_size
        self.calls = []
        self.request_headers = []
        self.incremental_keys = None
        self._failures = []
        self._path_failures = {}
        self._extra_headers = {}

    def fail_next(self, status, body=None, headers=None):
        self._failures.append((status, body, dict(headers or {})))

    def fail_path(self, path, status, body=None, headers=None):
        self._path_failures[path] = (status, body, dict(headers or {}))

    def rate_limit(self, retry_after=42):
        self.fail_next(429, {"errorMessages": ["rate"]}, {"Retry-After": str(retry_after)})

    def set_headers(self, **headers):
        self._extra_headers.update({k.replace("_", "-"): v for k, v in headers.items()})

    def _route(self, method, path, query, body):
        self.calls.append((method, path, query, body))
        if self._failures:
            return self._failures.pop(0)
        if path in self._path_failures:
            return self._path_failures.pop(path)
        if method == "GET" and path == "/rest/api/2/myself":
            return 200, self.identity, dict(self._extra_headers)
        if method == "GET" and path == "/rest/api/2/search/jql":
            return self._search(query)
        if method == "GET" and path == "/rest/api/2/user/assignable/search":
            return self._assignable_search(query)
        if path.startswith("/rest/api/2/issue/"):
            routed = self._route_issue_write(method, path, query, body)
            if routed is not None:
                return routed
        if method == "GET" and path.startswith("/rest/api/2/issue/"):
            key = urllib.parse.unquote(path.rsplit("/", 1)[1])
            for issue in self.issues:
                if issue["key"] == key:
                    return 200, issue, dict(self._extra_headers)
            return 404, {"errorMessages": ["Issue does not exist"]}, {}
        if path.startswith("/rest/agile/1.0/"):
            routed = self._route_agile(method, path, query, body)
            if routed is not None:
                return routed
        return 404, {"errorMessages": ["not found"]}, {}

    def _route_agile(self, method, path, query, body):
        parts = path[len("/rest/agile/1.0/"):].split("/")
        if method == "GET" and parts == ["board"]:
            project = query.get("projectKeyOrId")
            bid = self.boards.get(project)
            values = [] if bid is None else [{"id": bid, "name": "%s board" % project}]
            return 200, {"values": values}, {}
        if method == "GET" and len(parts) == 3 and parts[0] == "board" and parts[2] == "sprint":
            listed = next((v for k, v in self.sprints.items() if str(k) == parts[1]), None)
            if listed is None:
                return 404, {"errorMessages": ["Board does not exist"]}, {}
            state = query.get("state")
            return 200, {"values": [s for s in listed if state in (None, s["state"])]}, {}
        if method == "POST" and len(parts) == 3 and parts[0] == "sprint" and parts[2] == "issue":
            return self._add_to_sprint(parts[1], body)
        return None

    def _add_to_sprint(self, sprint_id, body):
        keys = (body or {}).get("issues") if isinstance(body, dict) else None
        if not (list(body or {}) == ["issues"] and isinstance(keys, list)
                and all(isinstance(k, str) for k in keys)):
            return 400, {"errorMessages": ["unsupported body"]}, {}
        sprint = next((s for listed in self.sprints.values() for s in listed
                       if str(s["id"]) == sprint_id), None)
        if sprint is None:
            return 404, {"errorMessages": ["Sprint does not exist"]}, {}
        found = [self._find_issue(k) for k in keys]
        if any(i is None for i in found):
            return 404, {"errorMessages": ["Issue does not exist"]}, {}
        for issue in found:
            issue["fields"][FIELD_IDS_DEFAULT["sprint"]] = [dict(sprint)]
            issue["fields"]["updated"] = _now_stamp()
        self.sprint_adds.append((sprint["id"], list(keys)))
        return 204, None, {}

    def _find_issue(self, key):
        return next((i for i in self.issues if i["key"] == key), None)

    def _route_issue_write(self, method, path, query, body):
        parts = urllib.parse.unquote(path[len("/rest/api/2/issue/"):]).split("/")
        missing = (404, {"errorMessages": ["Issue does not exist"]}, {})
        if len(parts) == 1 and method == "PUT":
            issue = self._find_issue(parts[0])
            if issue is None:
                return missing
            return self._apply_update(issue, body)
        if len(parts) == 2 and parts[1] == "editmeta" and method == "GET":
            if self._find_issue(parts[0]) is None:
                return missing
            return 200, {"fields": self._editmeta_for(parts[0])}, {}
        if len(parts) == 2 and parts[1] == "comment" and method in ("GET", "POST"):
            key = parts[0]
            if self._find_issue(key) is None:
                return missing
            if method == "GET":
                items = list(self.comments.get(key, []))
                if query.get("orderBy") == "-created":
                    items.reverse()
                limit = int(query.get("maxResults", len(items) or 1))
                return 200, {
                    "comments": items[:limit], "total": len(items),
                    "maxResults": limit, "startAt": 0,
                }, {}
            text = (body or {}).get("body")
            if not isinstance(text, str) or not text.strip():
                return 400, {"errorMessages": ["Comment body can not be empty"], "errors": {}}, {}
            comment = raw_comment(
                self._next_comment_id, text, author=_person(self.identity),
                created=_now_stamp(),
            )
            self._next_comment_id += 1
            self.comments.setdefault(key, []).append(comment)
            return 201, comment, {}
        if len(parts) == 2 and parts[1] == "transitions" and method in ("GET", "POST"):
            issue = self._find_issue(parts[0])
            if issue is None:
                return missing
            listed = self._transitions_for(parts[0])
            if method == "GET":
                return 200, {"expand": "transitions", "transitions": listed}, {}
            return self._apply_transition(issue, listed, body)
        if len(parts) == 2 and parts[1] == "assignee" and method == "PUT":
            issue = self._find_issue(parts[0])
            if issue is None:
                return missing
            return self._apply_assignee(issue, body)
        return None

    def _editmeta_for(self, key):
        if key in self.editmeta:
            return self.editmeta[key]
        if any(isinstance(v, dict) and "schema" in v for v in self.editmeta.values()):
            return self.editmeta
        return {}

    def _apply_update(self, issue, body):
        def bad(errors):
            return 400, {"errorMessages": [], "errors": errors}, {}

        if not isinstance(body, dict) or not set(body) <= {"fields", "update"} or not body:
            return bad({"body": "unsupported body"})
        fields = body.get("fields") or {}
        update = body.get("update") or {}
        if not isinstance(fields, dict) or not isinstance(update, dict):
            return bad({"body": "unsupported body"})
        for fid in fields:
            if fid in update:
                return bad({fid: "Field appears in both fields and update"})
        meta = self._editmeta_for(issue["key"])
        stored = {}
        for fid, value in fields.items():
            spec = meta.get(fid)
            if spec is None or "set" not in (spec.get("operations") or []):
                return bad({fid: "Field '%s' cannot be set. It is not on the appropriate "
                                 "screen, or unknown." % fid})
            ok, out = self._shape(spec, value)
            if not ok:
                return bad({fid: "unsupported body"})
            stored[fid] = out
        for fid, ops in update.items():
            spec = meta.get(fid)
            allowed = (spec or {}).get("operations") or []
            if spec is None or not ({"add", "remove"} & set(allowed)):
                return bad({fid: "Field '%s' cannot be set. It is not on the appropriate "
                                 "screen, or unknown." % fid})
            current = list(stored.get(fid, issue["fields"].get(fid)) or [])
            if not isinstance(ops, list):
                return bad({fid: "unsupported body"})
            for op in ops:
                if not (isinstance(op, dict) and len(op) == 1):
                    return bad({fid: "unsupported body"})
                verb, item = next(iter(op.items()))
                if verb not in ("add", "remove") or not isinstance(item, str):
                    return bad({fid: "unsupported body"})
                if verb == "add" and item not in current:
                    current.append(item)
                if verb == "remove" and item in current:
                    current.remove(item)
            stored[fid] = current
        issue["fields"].update(stored)
        issue["fields"]["updated"] = _now_stamp()
        return 204, None, {}

    @staticmethod
    def _shape(spec, value):
        schema = spec.get("schema") or {}
        kind = schema.get("type")
        allowed = spec.get("allowedValues") or []
        if kind == "priority":
            match = next((v for v in allowed if isinstance(value, dict)
                          and list(value) == ["name"] and v.get("name") == value["name"]), None)
            return (True, {"name": value["name"]}) if match else (False, None)
        if kind == "option":
            if value is None:
                return True, None
            match = next((v for v in allowed if isinstance(value, dict)
                          and list(value) == ["id"] and v.get("id") == value["id"]), None)
            return (True, dict(match)) if match else (False, None)
        if kind == "array" and schema.get("items") == "option":
            if not isinstance(value, list):
                return False, None
            out = []
            for entry in value:
                match = next((v for v in allowed if isinstance(entry, dict)
                              and list(entry) == ["id"] and v.get("id") == entry["id"]), None)
                if match is None:
                    return False, None
                out.append(dict(match))
            return True, out
        if kind == "string":
            return (True, value) if value is None or isinstance(value, str) else (False, None)
        if kind == "number":
            ok = value is None or (
                isinstance(value, (int, float)) and not isinstance(value, bool))
            return (True, value) if ok else (False, None)
        if kind == "array" and schema.get("items") == "string":
            ok = isinstance(value, list) and all(isinstance(v, str) for v in value)
            return (True, value) if ok else (False, None)
        return False, None

    def _transitions_for(self, key):
        if isinstance(self.transitions, dict):
            return self.transitions.get(key, [])
        return self.transitions

    def _apply_transition(self, issue, listed, body):
        tid = None
        if (
            isinstance(body, dict) and list(body) == ["transition"]
            and isinstance(body["transition"], dict) and list(body["transition"]) == ["id"]
        ):
            tid = body["transition"]["id"]
        chosen = next((t for t in listed if isinstance(tid, str) and t.get("id") == tid), None)
        if chosen is None:
            return 400, {"errorMessages": ["Transition id is not valid"], "errors": {}}, {}
        to = chosen["to"]
        issue["fields"]["status"] = {
            "name": to["name"],
            "statusCategory": {"key": (to.get("statusCategory") or {}).get("key", "")},
        }
        issue["fields"]["updated"] = _now_stamp()
        return 204, None, {}

    def _apply_assignee(self, issue, body):
        if not (isinstance(body, dict) and list(body) == ["accountId"]):
            return 400, {"errorMessages": [], "errors": {"assignee": "unsupported body"}}, {}
        account_id = body["accountId"]
        if account_id is None:
            issue["fields"]["assignee"] = None
        else:
            user = next((u for u in self.users if u["accountId"] == account_id), None)
            if user is None:
                return 400, {"errorMessages": [],
                             "errors": {"assignee": "User does not exist"}}, {}
            issue["fields"]["assignee"] = _person(user)
        issue["fields"]["updated"] = _now_stamp()
        return 204, None, {}

    def _assignable_search(self, query):
        if self._find_issue(query.get("issueKey", "")) is None:
            return 404, {"errorMessages": ["Issue does not exist"]}, {}
        needle = (query.get("query") or "").lower()
        found = [
            u for u in self.users
            if needle in u["displayName"].lower() or needle in u.get("emailAddress", "").lower()
        ]
        return 200, found[:int(query.get("maxResults", len(found) or 1))], {}

    def _search(self, query):
        issues = self.issues
        if "updated >=" in query.get("jql", "") and self.incremental_keys is not None:
            issues = [i for i in issues if i["key"] in self.incremental_keys]
        token = query.get("nextPageToken")
        page = int(token[1:]) if token else 0
        size = min(self.page_size, int(query.get("maxResults", self.page_size)))
        chunk = issues[page * size:(page + 1) * size]
        last = (page + 1) * size >= len(issues)
        data = {"issues": chunk, "isLast": last}
        if not last:
            data["nextPageToken"] = "p%d" % (page + 1)
        return 200, data, dict(self._extra_headers)

    def _respond(self, method, path, query, body):
        status, data, headers = self._route(method, path, query, body)
        raw = b"" if data is None else json.dumps(data).encode("utf-8")
        return status, raw, headers

    @staticmethod
    def _flatten(query):
        return {k: v[0] if len(v) == 1 else v for k, v in query.items()}

    def __call__(self, request, timeout=None):
        parsed = urllib.parse.urlparse(request.full_url)
        query = self._flatten(urllib.parse.parse_qs(parsed.query))
        body = json.loads(request.data) if request.data else None
        self.request_headers.append(dict(request.headers))
        status, raw, headers = self._respond(request.get_method(), parsed.path, query, body)
        if status >= 400:
            raise urllib.error.HTTPError(
                request.full_url, status, "error", headers, io.BytesIO(raw)
            )
        return FakeResponse(status, raw, headers)

    def serve(self, hang_secs=0):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(length) if length else b""
                parsed = urllib.parse.urlparse(self.path)
                query = fake._flatten(urllib.parse.parse_qs(parsed.query))
                body = json.loads(raw_body) if raw_body else None
                fake.request_headers.append(dict(self.headers))
                if hang_secs:
                    time.sleep(hang_secs)
                status, raw, headers = fake._respond(self.command, parsed.path, query, body)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass

            do_GET = do_PUT = do_POST = _handle

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()

        return "http://127.0.0.1:%d" % server.server_address[1], stop
