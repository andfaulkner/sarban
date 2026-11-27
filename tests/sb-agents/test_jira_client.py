#!/usr/bin/env python3
"""Unit tests for the Jira HTTP client and sync driver in sb-agents-jira.

Never touches the network beyond 127.0.0.1.

Run directly:  python3 tests/sb-agents/test_jira_client.py
"""

import base64
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent.parent / "scripts"
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402

_spec = importlib.util.spec_from_file_location("jira", SCRIPTS_DIR / "sb-agents-jira.py")
jira = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jira)

NOW = 1_800_000_000.0


def make_client(fake, now=NOW):
    return jira.JiraClient(
        "https://jira.test", "me@example.com", "tok", opener=fake, now=lambda: now
    )


def issues(n):
    return [fake_jira.raw_issue("PROJ-%d" % i) for i in range(1, n + 1)]


class RequestTests(unittest.TestCase):
    def test_auth_and_content_headers(self):
        fake = fake_jira.FakeJira(issues(1))
        make_client(fake).myself()
        headers = fake.request_headers[0]
        expected = "Basic " + base64.b64encode(b"me@example.com:tok").decode()
        self.assertEqual(headers["Authorization"], expected)
        self.assertEqual(headers["Accept"], "application/json")
        self.assertEqual(headers["Content-type"], "application/json")

    def test_myself(self):
        fake = fake_jira.FakeJira()
        status, identity = make_client(fake).myself()
        self.assertEqual(status, 200)
        self.assertEqual(identity, fake_jira.ME)

    def test_myself_failure_returns_none(self):
        fake = fake_jira.FakeJira()
        fake.fail_next(401, {"message": "no"})
        status, identity = make_client(fake).myself()
        self.assertEqual((status, identity), (401, None))

    def test_search_pages_until_last(self):
        fake = fake_jira.FakeJira(issues(5), page_size=2)
        status, found, _ = make_client(fake).search("project = PROJ", "summary", page_size=2)
        self.assertEqual(status, 200)
        self.assertEqual([i["key"] for i in found], ["PROJ-%d" % i for i in range(1, 6)])
        self.assertEqual(len(fake.calls), 3)
        self.assertNotIn("nextPageToken", fake.calls[0][2])
        self.assertEqual(fake.calls[1][2]["nextPageToken"], "p1")
        self.assertEqual(fake.calls[2][2]["nextPageToken"], "p2")

    def test_search_two_pages_exact(self):
        fake = fake_jira.FakeJira(issues(3), page_size=2)
        _, found, _ = make_client(fake).search("x", "summary", page_size=2)
        self.assertEqual(len(found), 3)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[1][2]["nextPageToken"], "p1")

    def test_query_encoding_round_trips(self):
        jql = '(assignee = currentUser()) AND updated >= -7m ORDER BY Rank ASC'
        fake = fake_jira.FakeJira(issues(1))
        make_client(fake).search(jql, "summary,status")
        query = fake.calls[0][2]
        self.assertEqual(query["jql"], jql)
        self.assertEqual(query["fields"], "summary,status")
        self.assertEqual(query["maxResults"], "100")

    def test_http_status_never_raises(self):
        fake = fake_jira.FakeJira()
        fake.fail_next(500, {"errorMessages": ["boom"]})
        status, data, _ = make_client(fake).get("/rest/api/2/myself")
        self.assertEqual(status, 500)
        self.assertEqual(data, {"errorMessages": ["boom"]})

    def test_response_headers_lowercased(self):
        fake = fake_jira.FakeJira()
        fake.set_headers(**{"X-Custom": "1"})
        _, _, headers = make_client(fake).get("/rest/api/2/myself")
        self.assertEqual(headers["x-custom"], "1")

    def test_issue_found_and_missing(self):
        fake = fake_jira.FakeJira(issues(1))
        client = make_client(fake)
        status, raw = client.issue("PROJ-1", "summary")
        self.assertEqual((status, raw["key"]), (200, "PROJ-1"))
        self.assertEqual(fake.calls[0][2], {"fields": "summary"})
        status, body = client.issue("PROJ-99", "summary")
        self.assertEqual(status, 404)
        self.assertEqual(body["errorMessages"], ["Issue does not exist"])

    def test_error_kind(self):
        self.assertEqual(jira.error_kind(401), "auth")
        self.assertEqual(jira.error_kind(403), "auth")
        self.assertEqual(jira.error_kind(429), "rate")
        self.assertEqual(jira.error_kind(502), "net")
        self.assertIsNone(jira.error_kind(404))
        self.assertIsNone(jira.error_kind(200))


class RateLimitTests(unittest.TestCase):
    def test_429_retry_after_sets_retry_at_and_stops_paging(self):
        fake = fake_jira.FakeJira(issues(5), page_size=2)
        fake.rate_limit(42)
        client = make_client(fake)
        status, found, _ = client.search("x", "summary", page_size=2)
        self.assertEqual(status, 429)
        self.assertEqual(found, [])
        self.assertEqual(client.retry_at, NOW + 42)
        self.assertEqual(len(fake.calls), 1)

    def test_429_without_header_defaults_to_60(self):
        fake = fake_jira.FakeJira()
        fake.fail_next(429, {})
        client = make_client(fake)
        client.myself()
        self.assertEqual(client.retry_at, NOW + 60)

    def test_remaining_zero_with_iso_reset(self):
        fake = fake_jira.FakeJira()
        fake.set_headers(**{
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": "2027-01-15T08:00:30Z",
        })
        client = make_client(fake)
        status, _ = client.myself()
        self.assertEqual(status, 200)
        self.assertEqual(client.retry_at, jira.parse_jira_time("2027-01-15T08:00:30Z"))

    def test_remaining_zero_with_epoch_reset_and_default(self):
        fake = fake_jira.FakeJira()
        fake.set_headers(**{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(NOW + 30)})
        client = make_client(fake)
        client.myself()
        self.assertEqual(client.retry_at, NOW + 30)
        fake2 = fake_jira.FakeJira()
        fake2.set_headers(**{"X-RateLimit-Remaining": "0"})
        client2 = make_client(fake2)
        client2.myself()
        self.assertEqual(client2.retry_at, NOW + 60)

    def test_remaining_zero_mid_search_stops_paging(self):
        fake = fake_jira.FakeJira(issues(5), page_size=2)
        fake.set_headers(**{"X-RateLimit-Remaining": "0"})
        client = make_client(fake)
        status, found, _ = client.search("x", "summary", page_size=2)
        self.assertEqual((status, len(found), len(fake.calls)), (200, 2, 1))
        self.assertTrue(client.search_incomplete)

    def test_stale_retry_at_is_cleared(self):
        fake = fake_jira.FakeJira(issues(1))
        client = make_client(fake)
        client.retry_at = NOW - 5
        client.myself()
        self.assertIsNone(client.retry_at)


class TransportTests(unittest.TestCase):
    def test_connection_refused_raises_net(self):
        fake = fake_jira.FakeJira()
        base, stop = fake.serve()
        stop()
        client = jira.JiraClient(base, "e", "t")
        with self.assertRaises(jira.JiraError) as ctx:
            client.myself()
        self.assertEqual(ctx.exception.kind, "net")
        self.assertTrue(ctx.exception.msg)

    def test_timeout_raises_timeout(self):
        fake = fake_jira.FakeJira()
        base, stop = fake.serve(hang_secs=2)
        try:
            client = jira.JiraClient(base, "e", "t")
            with self.assertRaises(jira.JiraError) as ctx:
                client.get("/rest/api/2/myself", timeout=0.2)
        finally:
            stop()
        self.assertEqual(ctx.exception.kind, "timeout")

    def test_real_socket_round_trip_and_base_url_env(self):
        fake = fake_jira.FakeJira(issues(2))
        base, stop = fake.serve()
        try:
            with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_BASE_URL": base + "/"}):
                url = jira.jira_base_url()
                self.assertEqual(url, base)
                client = jira.JiraClient(url, "e", "t")
                status, found, _ = client.search("x", "summary")
        finally:
            stop()
        self.assertEqual((status, len(found)), (200, 2))

    def test_base_url_default(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_BASE_URL": "", "JIRA_DOMAIN": ""}):
            self.assertEqual(jira.jira_base_url(), jira.JIRA_BASE_URL_DEFAULT)

    def test_base_url_from_jira_domain(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_BASE_URL": "", "JIRA_DOMAIN": ""}):
            self.assertEqual(
                jira.jira_base_url({"JIRA_DOMAIN": "acme.atlassian.net"}.get),
                "https://acme.atlassian.net")
            self.assertEqual(
                jira.jira_base_url({"JIRA_DOMAIN": "https://acme.atlassian.net/"}.get),
                "https://acme.atlassian.net")
        with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_BASE_URL": "https://x.test", "JIRA_DOMAIN": "acme.atlassian.net"}):
            self.assertEqual(jira.jira_base_url(), "https://x.test")


class PerformSyncTests(unittest.TestCase):
    def setUp(self):
        self.config = jira.default_columns_config()

    def test_full_sync_happy_path(self):
        fake = fake_jira.FakeJira(
            [fake_jira.raw_issue("PROJ-1", flagged=True), fake_jira.raw_issue("PROJ-2")]
        )
        client = make_client(fake)
        result = jira.perform_sync(
            client, jira.fresh_cache("https://jira.test"), "full", self.config, now=NOW
        )
        self.assertTrue(result["ok"])
        self.assertIsNone(result["error"])
        self.assertEqual(result["identity"]["accountId"], fake_jira.ME["accountId"])
        self.assertEqual([i["key"] for i in result["issues"]], ["PROJ-1", "PROJ-2"])
        self.assertTrue(result["issues"][0]["flagged"])
        self.assertEqual(result["issues"][0]["url"], "https://jira.test/browse/PROJ-1")
        paths = [c[1] for c in fake.calls]
        self.assertEqual(paths, ["/rest/api/2/myself", "/rest/api/2/search/jql"])
        self.assertIn("customfield_10100", fake.calls[1][2]["fields"])
        self.assertIn("resolution = Unresolved", fake.calls[1][2]["jql"])

    def test_cached_identity_skips_myself(self):
        fake = fake_jira.FakeJira(issues(1))
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        jira.perform_sync(make_client(fake), cache, "full", self.config, now=NOW)
        self.assertEqual([c[1] for c in fake.calls], ["/rest/api/2/search/jql"])

    def test_incremental_uses_incremental_jql(self):
        fake = fake_jira.FakeJira(issues(1))
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        cache["synced_at"] = jira.iso_utc(NOW - 300)
        cache["issues"] = {"PROJ-1": {"key": "PROJ-1"}}
        result = jira.perform_sync(make_client(fake), cache, "incremental", self.config, now=NOW)
        self.assertEqual(result["kind"], "incremental")
        self.assertIn("updated >=", fake.calls[0][2]["jql"])
        self.assertIn("key in (PROJ-1)", fake.calls[0][2]["jql"])

    def test_incremental_without_synced_at_becomes_full(self):
        fake = fake_jira.FakeJira(issues(1))
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        result = jira.perform_sync(make_client(fake), cache, "incremental", self.config, now=NOW)
        self.assertEqual(result["kind"], "full")

    def test_401_is_auth_error(self):
        fake = fake_jira.FakeJira(issues(1))
        fake.fail_next(401, {"message": "no"})
        result = jira.perform_sync(
            make_client(fake), jira.fresh_cache(), "full", self.config, now=NOW
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["kind"], "auth")
        self.assertEqual(result["error"]["msg"], "401 - check JIRA_API_TOKEN")

    def test_429_is_rate_error_with_retry_after(self):
        fake = fake_jira.FakeJira(issues(1))
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        fake.rate_limit(42)
        result = jira.perform_sync(make_client(fake), cache, "full", self.config, now=NOW)
        self.assertEqual(result["error"]["kind"], "rate")
        self.assertEqual(result["error"]["retry_after"], 42)
        self.assertEqual(len(fake.calls), 1)

    def test_incomplete_search_is_rate_error_not_partial_success(self):
        fake = fake_jira.FakeJira(issues(5), page_size=2)
        fake.set_headers(**{"X-RateLimit-Remaining": "0"})
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        result = jira.perform_sync(make_client(fake), cache, "full", self.config, now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["kind"], "rate")

    def test_5xx_is_net_error(self):
        fake = fake_jira.FakeJira(issues(1))
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        fake.fail_next(503, {})
        result = jira.perform_sync(make_client(fake), cache, "full", self.config, now=NOW)
        self.assertEqual(result["error"]["kind"], "net")

    def test_transport_error_is_net_error(self):
        fake = fake_jira.FakeJira()
        base, stop = fake.serve()
        stop()
        client = jira.JiraClient(base, "e", "t")
        result = jira.perform_sync(client, jira.fresh_cache(), "full", self.config, now=NOW)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["kind"], "net")
        self.assertTrue(result["error"]["msg"])

    def test_apply_sync_result_ok_saves_cache(self):
        fake = fake_jira.FakeJira(issues(2))
        client = make_client(fake)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.json"
            with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_CACHE": str(path)}):
                cache = jira.fresh_cache()
                result = jira.perform_sync(client, cache, "full", self.config, now=NOW)
                cache, ghosts, summary = jira.apply_sync_result(cache, result, NOW)
                self.assertEqual(summary, "Jira synced — 2 tickets")
                self.assertEqual(ghosts, [])
                self.assertEqual(len(jira.load_jira_cache(path)["issues"]), 2)

    def test_apply_sync_result_error_summaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.json"
            with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_CACHE": str(path)}):
                cache = jira.fresh_cache()
                err = {"ok": False, "error": {"kind": "rate", "msg": "x", "retry_after": 42}}
                cache, _, summary = jira.apply_sync_result(cache, err, NOW)
                self.assertEqual(summary, "jira: rate limited, retry in 42s")
                self.assertEqual(cache["error"]["retry_at"], jira.iso_utc(NOW + 42))
                err = {"ok": False, "error": {"kind": "net", "msg": "refused", "retry_after": None}}
                _, _, summary = jira.apply_sync_result(cache, err, NOW)
                self.assertEqual(summary, "jira: refused")

    def _cached_identity(self):
        cache = jira.fresh_cache()
        cache["identity"] = dict(fake_jira.ME)
        return cache

    def test_empty_full_sync_with_dead_token_is_auth_error(self):
        fake = fake_jira.FakeJira([])
        fake.fail_path("/rest/api/2/myself", 401, {"message": "no"})
        result = jira.perform_sync(
            make_client(fake), self._cached_identity(), "full", self.config, now=NOW
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["kind"], "auth")
        self.assertEqual(result["error"]["msg"], "401 - check JIRA_API_TOKEN")
        self.assertEqual(
            [c[1] for c in fake.calls], ["/rest/api/2/search/jql", "/rest/api/2/myself"]
        )

    def test_empty_full_sync_with_valid_token_is_ok(self):
        fake = fake_jira.FakeJira([])
        result = jira.perform_sync(
            make_client(fake), self._cached_identity(), "full", self.config, now=NOW
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(
            [c[1] for c in fake.calls], ["/rest/api/2/search/jql", "/rest/api/2/myself"]
        )

    def test_empty_full_sync_after_fresh_identity_does_not_recheck(self):
        fake = fake_jira.FakeJira([])
        result = jira.perform_sync(
            make_client(fake), jira.fresh_cache(), "full", self.config, now=NOW
        )
        self.assertTrue(result["ok"])
        self.assertEqual(
            [c[1] for c in fake.calls], ["/rest/api/2/myself", "/rest/api/2/search/jql"]
        )

    def test_empty_incremental_sync_does_not_recheck_identity(self):
        fake = fake_jira.FakeJira([])
        cache = self._cached_identity()
        cache["synced_at"] = jira.iso_utc(NOW - 300)
        cache["issues"] = {"PROJ-1": {"key": "PROJ-1"}}
        result = jira.perform_sync(make_client(fake), cache, "incremental", self.config, now=NOW)
        self.assertTrue(result["ok"])
        self.assertEqual([c[1] for c in fake.calls], ["/rest/api/2/search/jql"])

    def test_dead_token_does_not_ghost_cached_tickets(self):
        fake = fake_jira.FakeJira([])
        fake.fail_path("/rest/api/2/myself", 401, {"message": "no"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.json"
            with mock.patch.dict(os.environ, {"SB_AGENTS_JIRA_CACHE": str(path)}):
                cache = jira.fresh_cache("https://jira.test")
                cache["identity"] = dict(fake_jira.ME)
                cache["synced_at"] = jira.iso_utc(NOW - 3600)
                cache["issues"] = {
                    "PROJ-1": jira.normalize_issue(
                        fake_jira.raw_issue("PROJ-1"), None, "https://jira.test", NOW
                    )
                }
                result = jira.perform_sync(make_client(fake), cache, "full", self.config, now=NOW)
                cache, new_ghosts, summary = jira.apply_sync_result(cache, result, NOW)
        self.assertIn("PROJ-1", cache["issues"])
        self.assertEqual(cache["ghosts"], {})
        self.assertEqual(new_ghosts, [])
        self.assertEqual(cache["error"]["kind"], "auth")
        self.assertEqual(summary, "jira: 401 - check JIRA_API_TOKEN")


class WriteTests(unittest.TestCase):
    def test_set_description_puts_exact_body(self):
        fake = fake_jira.FakeJira(issues(1))
        status, data = make_client(fake).set_description("PROJ-1", "new")
        self.assertEqual(status, 204)
        self.assertEqual(
            fake.calls[-1],
            ("PUT", "/rest/api/2/issue/PROJ-1", {}, {"fields": {"description": "new"}}),
        )
        self.assertEqual(fake.issues[0]["fields"]["description"], "new")

    def test_set_description_error_returns_status_without_raising(self):
        fake = fake_jira.FakeJira(issues(1))
        fake.fail_next(400, {"errorMessages": ["nope"], "errors": {}})
        status, data = make_client(fake).set_description("PROJ-1", "x")
        self.assertEqual((status, data["errorMessages"]), (400, ["nope"]))

    def test_editmeta_returns_fields_and_update_fields_puts_body(self):
        fake = fake_jira.FakeJira(issues(1))
        client = make_client(fake)
        status, fields = client.editmeta("PROJ-1")
        self.assertEqual(status, 200)
        self.assertIn("customfield_12525", fields)
        self.assertEqual(fake.calls[-1][:2], ("GET", "/rest/api/2/issue/PROJ-1/editmeta"))
        body = {"fields": {"customfield_12525": {"id": "13451"}},
                "update": {"labels": [{"add": "x"}]}}
        status, _ = client.update_fields("PROJ-1", body)
        self.assertEqual(status, 204)
        self.assertEqual(fake.calls[-1], ("PUT", "/rest/api/2/issue/PROJ-1", {}, body))
        self.assertEqual(fake.issues[0]["fields"]["labels"], ["x"])
        status, data = client.update_fields("PROJ-1", {"fields": {"customfield_12525": {"id": "1"}}})
        self.assertEqual(status, 400)
        self.assertIn("customfield_12525", data["errors"])

    def test_comments_query_and_newest_last(self):
        fake = fake_jira.FakeJira(
            issues(1),
            comments={"PROJ-1": [fake_jira.raw_comment(i, "c%d" % i) for i in range(1, 31)]},
        )
        status, items = make_client(fake).comments("PROJ-1")
        self.assertEqual(status, 200)
        self.assertEqual(
            fake.calls[-1][:3],
            ("GET", "/rest/api/2/issue/PROJ-1/comment",
             {"orderBy": "-created", "maxResults": "25"}),
        )
        self.assertEqual(len(items), 25)
        self.assertEqual([items[0]["id"], items[-1]["id"]], ["6", "30"])

    def test_comments_failure_returns_none(self):
        fake = fake_jira.FakeJira(issues(1))
        self.assertEqual(make_client(fake).comments("NOPE-1"), (404, None))

    def test_add_comment_posts_exact_body_and_normalises(self):
        fake = fake_jira.FakeJira(issues(1))
        status, item = make_client(fake).add_comment("PROJ-1", "hi")
        self.assertEqual(status, 201)
        self.assertEqual(
            fake.calls[-1],
            ("POST", "/rest/api/2/issue/PROJ-1/comment", {}, {"body": "hi"}),
        )
        self.assertEqual((item["id"], item["body"]), ("1000", "hi"))
        self.assertEqual(item["author"]["displayName"], "Test User")

    def test_add_comment_error_returns_raw_data(self):
        fake = fake_jira.FakeJira(issues(1))
        status, data = make_client(fake).add_comment("PROJ-1", " ")
        self.assertEqual(status, 400)
        self.assertEqual(data["errorMessages"], ["Comment body can not be empty"])


if __name__ == "__main__":
    unittest.main()
