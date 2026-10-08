"""Scripted in-process Jira for the cb agents tests (shared helper, not a suite).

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

FIELD_IDS_DEFAULT = {
    "flagged": "customfield_10100",
    "sprint": "customfield_10105",
    "feature_flag": "customfield_12021",
}

ME = {
    "accountId": "712020:me",
    "displayName": "Test User",
    "emailAddress": "me@example.com",
}
OTHER = {"accountId": "712020:other", "displayName": "Jane Doe"}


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
              sprint=None, feature_flag="", field_ids=FIELD_IDS_DEFAULT):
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
    if parent:
        fields["parent"] = {"key": parent[0], "fields": {"summary": parent[1]}}
    return {"id": str(abs(hash(key)) % 10 ** 6), "key": key, "fields": fields}


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status = status
        self.code = status
        self.headers = dict(headers or {})
        self._body = body

    def read(self):
        return self._body


class FakeJira:
    def __init__(self, issues=(), identity=ME, page_size=100):
        self.issues = list(issues)
        self.identity = identity
        self.page_size = page_size
        self.calls = []
        self.request_headers = []
        self.incremental_keys = None
        self._failures = []
        self._extra_headers = {}

    def fail_next(self, status, body=None, headers=None):
        self._failures.append((status, body, dict(headers or {})))

    def rate_limit(self, retry_after=42):
        self.fail_next(429, {"errorMessages": ["rate"]}, {"Retry-After": str(retry_after)})

    def set_headers(self, **headers):
        self._extra_headers.update({k.replace("_", "-"): v for k, v in headers.items()})

    def _route(self, method, path, query, body):
        self.calls.append((method, path, query, body))
        if self._failures:
            return self._failures.pop(0)
        if method == "GET" and path == "/rest/api/2/myself":
            return 200, self.identity, dict(self._extra_headers)
        if method == "GET" and path == "/rest/api/2/search/jql":
            return self._search(query)
        if method == "GET" and path.startswith("/rest/api/2/issue/"):
            key = urllib.parse.unquote(path.rsplit("/", 1)[1])
            for issue in self.issues:
                if issue["key"] == key:
                    return 200, issue, dict(self._extra_headers)
            return 404, {"errorMessages": ["Issue does not exist"]}, {}
        return 404, {"errorMessages": ["not found"]}, {}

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
