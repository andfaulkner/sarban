#!/usr/bin/env python3
"""Unit tests for .claude/skills/scrape-site/scripts/scrape_site.py. No network: a fake fetcher serves a dict."""
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, ".claude", "skills", "scrape-site", "scripts", "scrape_site.py")

spec = importlib.util.spec_from_file_location("scrape_site", SCRIPT)
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

NAV = '<nav><ul><li><a href="/">Home</a></li><li><a href="/about">About us</a></li>' \
      '<li><a href="/products/">Products</a></li></ul></nav>'
FOOT = "<footer><p>Example Ltd, 1 Main Street</p><p>All rights reserved</p></footer>"


def html(title, body, head=""):
    return (f'<!doctype html><html lang="en"><head><title>{title}</title>{head}</head>'
            f"<body>{NAV}<main>{body}</main>{FOOT}</body></html>")


LONG = " ".join(f"word{i}" for i in range(60))


class FakeFetcher:
    """Serves `site` ({url: body | (status, ctype, body) | [responses in turn]}). Unknown URLs are 404."""

    def __init__(self, site):
        self.site, self.delay, self.requests, self.log = site, 0, 0, []
        self.ua = ss.UA_DEFAULT

    def get(self, url, accept="", max_bytes=None, headers=None, quick=False):
        self.requests += 1
        self.log.append(url)
        entry = self.site.get(url)
        if isinstance(entry, list):
            entry = entry.pop(0) if len(entry) > 1 else entry[0]
        if entry is None:
            return ss.Resp(url, url, 404, {"Content-Type": "text/html"}, b"<html>not found</html>", error="HTTP 404")
        status, ctype, body, final = 200, "text/html; charset=utf-8", entry, url
        if isinstance(entry, tuple):
            status, ctype, body = entry[:3]
            final = entry[3] if len(entry) > 3 else url
        if isinstance(body, str):
            body = body.encode("utf-8")
        return ss.Resp(url, final, status, {"Content-Type": ctype}, body, error=None if status == 200 else f"HTTP {status}")


def make_site():
    b = "https://example.com"
    return {
        b + "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /private/\nsitemap: " + b + "/sitemap.xml\n"),
        b + "/sitemap.xml": (200, "text/xml", '<?xml version="1.0"?><sitemapindex><sitemap><loc>' + b +
                             "/sitemap-pages.xml</loc></sitemap></sitemapindex>"),
        b + "/sitemap-pages.xml": (200, "text/xml", "<urlset><url><loc>" + b + "/</loc></url><url><loc>" + b +
                                   "/orphan</loc></url><url><loc>" + b + "/private/secret</loc></url></urlset>"),
        b + "/": html("Home", f'<h1>Welcome</h1><p>{LONG}</p><p><a href="/about">About</a><a href="/products/">Products</a>'
                              '<a href="/files/brochure.pdf">Brochure</a><a href="https://other.example.org/x">Other</a>'
                              '<a href="/logo.png">Logo</a><a href="/moved">Moved</a></p>'),
        b + "/about": html("About", f"<h1>About us</h1><p>We make things. {LONG}</p>"),
        b + "/products/": html("Products", '<h1>Products</h1><h2>Overview</h2><p>Two products exist here today.</p>'
                                           '<ul><li><a href="/products/alpha">Alpha</a></li>'
                                           '<li><a href="/products/beta?utm_source=x">Beta</a></li></ul>'),
        b + "/products/alpha": html("Alpha", f"<h1>Alpha</h1><h2>Overview</h2><p>Alpha is the first product. {LONG}</p>"
                                             "<table><tr><th>Spec</th><th>Value</th></tr><tr><td>Weight</td><td>2 kg</td></tr></table>"),
        b + "/products/beta": html("Beta", f"<h1>Beta</h1><h2>Overview</h2><p>Beta is the second product. {LONG} extra</p>"),
        b + "/orphan": html("Orphan", f"<h1>Orphan page</h1><p>Only the sitemap knows this page. {LONG} more</p>"),
        b + "/moved": (200, "text/html", html("About", f"<h1>About us</h1><p>We make things. {LONG}</p>"), b + "/about"),
    }


def crawl(site, *args, start="https://example.com/"):
    out = tempfile.mkdtemp(prefix="scrape-site-test-")
    opts = ss.parse_args(["crawl", start, "--out", out, "--workers", "2", "--delay", "0", *args])
    fetcher = site if isinstance(site, FakeFetcher) else FakeFetcher(site)
    c = ss.Crawl(start, opts, fetcher=fetcher).run()
    return c, os.path.join(out, "example.com")


def read(folder, name):
    with open(os.path.join(folder, name), encoding="utf-8") as f:
        return f.read()


class UrlTest(unittest.TestCase):
    def test_clean_url(self):
        base = "https://Example.com/a/b"
        self.assertEqual(ss.clean_url("../c?utm_source=x&id=2#frag", base), "https://example.com/c?id=2")
        self.assertEqual(ss.clean_url("my file.pdf", base), "https://example.com/a/my%20file.pdf")
        for bad in ("mailto:a@b.c", "javascript:void(0)", "#top", "tel:123", '\\"https://x.com/y\\"', "ftp://x/y", ""):
            self.assertEqual(ss.clean_url(bad, base), "", bad)

    def test_url_key_ignores_scheme_www_slash_index(self):
        keys = {ss.url_key(u) for u in ("https://www.example.com/a/", "http://example.com/a",
                                        "https://example.com/a/index.html")}
        self.assertEqual(keys, {"example.com/a"})
        self.assertEqual(ss.url_key("https://example.com/a?b=1&a=2"), ss.url_key("https://example.com/a?a=2&b=1"))

    def test_page_file(self):
        self.assertEqual(ss.page_file("https://example.com/"), "index.md")
        self.assertEqual(ss.page_file("https://example.com/en/Our Products/x.html"), "en/Our-Products/x.md")
        self.assertRegex(ss.page_file("https://example.com/list?page=2"), r"^list_q-[0-9a-f]{8}\.md$")

    def test_scope(self):
        s = ss.Scope("https://www.example.com/en/home", prefix="/en/")
        self.assertTrue(s.allows("https://example.com/en/products"))
        self.assertFalse(s.allows("https://example.com/fr/produits"))
        self.assertFalse(s.allows("https://other.com/en/x"))
        self.assertFalse(s.allows("https://example.com/en/a/b/a/b/a/b"))  # repeated segments: a trap
        self.assertFalse(s.allows("https://example.com/en/wp-json/wp/v2/pages"))
        self.assertEqual((s.rank("https://example.com/en/x"), s.rank("https://example.com/fr/x")), (0, 1))
        sub = ss.Scope("https://example.com/", subdomains=True)
        self.assertTrue(sub.allows("https://docs.example.com/x"))

    def test_query_variants_are_capped(self):
        s = ss.Scope("https://example.com/", max_variants=2)
        got = [s.take_variant(f"https://example.com/list?page={i}") for i in range(4)]
        self.assertEqual(got, [True, True, False, False])


class ExtractTest(unittest.TestCase):
    def md(self, body, **kw):
        ex = ss.Extractor("https://example.com/dir/page", **kw).feed_all(body)
        return ss.render_blocks(ex.blocks), ex

    def test_blocks_and_skipped_tags(self):
        md, ex = self.md("<h1>Title</h1><script>var x='<p>no</p>'</script><style>p{}</style>"
                         "<p>Hello <b>big</b> world<br>line two</p><ul><li>one<li>two<ul><li>deep</li></ul></li></ul>"
                         "<ol><li>first</li><li>second</li></ol><blockquote>quoted</blockquote><pre>a\n  b</pre>"
                         '<a href="#main">Skip to content</a>')
        self.assertEqual(md, "# Title\n\nHello big world\nline two\n\n- one\n- two\n  - deep\n\n1. first\n2. second\n\n"
                             "> quoted\n\n```\na\n  b\n```")

    def test_data_table_becomes_pipe_table_layout_table_does_not(self):
        md, _ = self.md("<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>x|y</td></tr></table>")
        self.assertEqual(md, "| A | B |\n| --- | --- |\n| 1 | x\\|y |")
        md, _ = self.md("<table><tr><td><h2>Left</h2><p>Para one</p></td><td><p>Right</p></td></tr></table>")
        self.assertEqual(md, "## Left\n\nPara one\n\nRight")

    def test_links_alt_text_and_adjacent_anchors(self):
        md, ex = self.md('<p><a href="/a">One</a><a href="b.html?utm_medium=z">Two</a> <img src="x.png" alt="A chart">'
                         '<img src="y.png" alt="y.png"></p>')
        self.assertEqual(md, "One Two [image: A chart]")
        self.assertEqual(ex.links, ["https://example.com/a", "https://example.com/dir/b.html"])
        md, _ = self.md('<p><span>\u201cA quote.\u201d</span><span>by <small>Author</small></span></p>')
        self.assertEqual(md, "\u201cA quote.\u201d by Author")
        md, _ = self.md('<p>See <a href="/a">the docs</a>.</p>', links=True)
        self.assertEqual(md, "See [the docs](https://example.com/a).")
        md, _ = self.md('<p><img src="x.png" alt="A chart"> text</p>', alt=False)
        self.assertEqual(md, "text")

    def test_head_meta_and_chrome_zones(self):
        _, ex = self.md('<html lang="fr"><head><title> My  page </title><meta name="description" content="Desc">'
                        '<link rel="canonical" href="/canon"></head><body><header><p>Top</p></header>'
                        '<article><header><h1>Post</h1></header><p>Body</p></article><div role="contentinfo">Foot</div>')
        self.assertEqual((ex.title, ex.lang, ex.meta["description"], ex.canonical),
                         ("My page", "fr", "Desc", "https://example.com/canon"))
        self.assertEqual([(b.text, b.chrome) for b in ex.blocks],
                         [("Top", True), ("Post", False), ("Body", False), ("Foot", True)])

    def test_shell_page_and_embedded_json(self):
        shell = ss.Page("https://example.com/", '<html><body><div id="root"></div><script src="app.js"></script></body></html>')
        self.assertTrue(shell.shell and shell.js_markers and shell.source == "html")
        data = {"props": {"body": "<p>" + LONG + "</p>", "id": "abc123", "url": "https://example.com/some/long/path/here"}}
        page = ss.Page("https://example.com/", '<div id="__next"></div><script id="__NEXT_DATA__" type="application/json">'
                       + json.dumps(data) + "</script>")
        self.assertEqual(page.source, "embedded-json")
        self.assertIn("word59", ss.render_blocks(page.blocks))
        self.assertNotIn("abc123", ss.render_blocks(page.blocks))

    def test_split_shared_keeps_lone_repeated_heading(self):
        pages = [ss.Page(f"https://example.com/p{i}", html(f"P{i}", f"<h2>Overview</h2><p>Unique text number {i} {LONG}</p>"))
                 for i in range(6)]
        shared = ss.split_shared(pages)
        self.assertEqual([b.text for b in shared],
                         ["Home", "About us", "Products", "Example Ltd, 1 Main Street", "All rights reserved"])
        self.assertTrue(ss.render_blocks(pages[2].blocks).startswith("## Overview\n\nUnique text number 2"))

    def test_split_shared_small_site_uses_zones(self):
        pages = [ss.Page("https://example.com/", html("A", "<p>Only page</p>"))]
        shared = ss.split_shared(pages)
        self.assertEqual(ss.render_blocks(pages[0].blocks), "Only page")
        self.assertIn("Home", [b.text for b in shared])


class DiscoveryTest(unittest.TestCase):
    def test_robots_and_sitemaps(self):
        site = make_site()
        site["https://example.com/sitemap-pages.xml"] = (200, "application/x-gzip", gzip.compress(
            b"<urlset><url><loc>https://example.com/a?x=1&amp;y=2</loc></url><url><loc><![CDATA[https://example.com/b]]></loc></url></urlset>"))
        f = FakeFetcher(site)
        rp, sitemaps, _ = ss.load_robots(f, "https://example.com")
        self.assertEqual(sitemaps, ["https://example.com/sitemap.xml"])
        self.assertFalse(rp.can_fetch(ss.ROBOTS_NAME, "https://example.com/private/x"))
        urls, read_n, unread = ss.read_sitemaps(f, sitemaps)
        self.assertEqual((urls, read_n, unread), (["https://example.com/a?x=1&y=2", "https://example.com/b"], 2, 0))

    def test_a_sitemap_that_fails_gets_one_more_try_and_is_reported_if_it_still_fails(self):
        b = "https://example.com/"
        index = "<sitemapindex>" + "".join(f"<sitemap><loc>{b}{n}.xml</loc></sitemap>" for n in "abcde") \
            + "</sitemapindex>"
        f = FakeFetcher({b + "sitemap.xml": (200, "text/xml", index),
                         b + "a.xml": (200, "text/xml", f"<urlset><url><loc>{b}a</loc></url></urlset>"),
                         b + "b.xml": [status_page(503), (200, "text/xml", f"<urlset><url><loc>{b}b</loc></url></urlset>")],
                         b + "c.xml": (0, "text/xml", ""),
                         b + "d.xml": (200, "application/x-gzip", b"\x1f\x8b cut off")})
        failed = []
        urls, read_n, unread = ss.read_sitemaps(f, [b + "sitemap.xml"], failed=failed)
        self.assertEqual((urls, read_n, unread), ([b + "a", b + "b"], 3, 0))
        self.assertEqual(failed, [b + "c.xml", b + "d.xml"])
        self.assertEqual(f.log.count(b + "c.xml"), 2)
        self.assertEqual(f.log.count(b + "e.xml"), 1, "a 404 is not tried again")

    def test_discovery_files_come_from_the_cache_on_a_second_run(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        runs = []
        for broken in (False, True):  # the second time the network would cut the sitemap off
            site = make_site()
            if broken:
                site["https://example.com/sitemap-pages.xml"] = (0, "text/xml", "")
            fetcher = FakeFetcher(site)
            opts = ss.parse_args(["crawl", "https://example.com/", "--out", out, "--delay", "0"])
            c = ss.Crawl("https://example.com/", opts, fetcher=fetcher).run()
            runs.append((c.discovery, sorted(p.url for p in c.pages), fetcher.log))
        self.assertEqual(runs[0][:2], runs[1][:2])
        self.assertIn("https://example.com/orphan", runs[1][1])
        self.assertNotIn("https://example.com/sitemap-pages.xml", runs[1][2])
        self.assertNotIn("https://example.com/robots.txt", runs[1][2])

    def test_html_served_for_missing_files_is_not_a_sitemap_or_robots(self):
        soft404 = html("Home", "<p>Soft 404</p>")
        f = FakeFetcher({"https://example.com/robots.txt": soft404, "https://example.com/sitemap.xml": soft404,
                         "https://example.com/llms.txt": soft404})
        self.assertEqual(ss.load_robots(f, "https://example.com"), (None, [], None))
        self.assertEqual(ss.read_sitemaps(f, ["https://example.com/sitemap.xml"]), ([], 0, 0))
        self.assertEqual(ss.load_llms(f, "https://example.com"), {})

    def test_wordpress_api_pages_through_types(self):
        b = "https://example.com/wp-json/wp/v2/"
        first = json.dumps([{"link": f"https://example.com/p{i}/"} for i in range(100)])
        f = FakeFetcher({
            b + "types": (200, "application/json", json.dumps({"page": {"rest_base": "pages"}, "post": {"rest_base": "posts"},
                                                               "attachment": {"rest_base": "media"}})),
            b + "pages?per_page=100&page=1&_fields=link": (200, "application/json", first),
            b + "pages?per_page=100&page=2&_fields=link": (200, "application/json", '[{"link": "https://example.com/last/"}]'),
            b + "posts?per_page=100&page=1&_fields=link": (200, "application/json", "[]"),
        })
        urls, counts = ss.wordpress_urls(f, "https://example.com")
        self.assertEqual((len(urls), urls[-1], counts), (101, "https://example.com/last/", {"page": 101}))
        self.assertFalse(any("media" in u for u in f.log))
        self.assertEqual(ss.wordpress_urls(FakeFetcher({}), "https://example.com"), ([], {}))


class FetcherTest(unittest.TestCase):
    def test_truncated_gzip_raises_instead_of_returning_garbage(self):
        whole = gzip.compress(b"x" * 5000)
        self.assertEqual(ss.Fetcher._inflate(whole, {"Content-Encoding": "gzip"}), b"x" * 5000)
        with self.assertRaises(Exception):
            ss.Fetcher._inflate(whole[:20], {"Content-Encoding": "gzip"})

    def test_cut_connections_are_retried(self):
        f = ss.Fetcher(delay=0, retries=3)
        answers = [ss.Resp("u", error="IncompleteRead", cut=True), ss.Resp("u", error="RemoteDisconnected", cut=True),
                   ss.Resp("u", "u", 200, {}, b"ok")]
        f._once = lambda *a: answers.pop(0)
        self.assertEqual(f.get("u").body, b"ok")
        self.assertEqual(f.delay, 0)  # a cut connection does not slow the crawl down

    def test_quick_mode_does_not_retry_a_timeout(self):
        f = ss.Fetcher(delay=0, retries=3)
        calls = []
        f._once = lambda *a: calls.append(1) or ss.Resp("u", error="TimeoutError: timed out")
        self.assertEqual(f.get("u", quick=True).status, 0)
        self.assertEqual(len(calls), 1)


class CrawlTest(unittest.TestCase):
    def setUp(self):
        self.dirs = []

    def tearDown(self):
        for d in self.dirs:
            shutil.rmtree(os.path.dirname(d), ignore_errors=True)

    def crawl(self, site, *args, **kw):
        c, folder = crawl(site, *args, **kw)
        self.dirs.append(folder)
        return c, folder

    def test_whole_site(self):
        c, out = self.crawl(make_site())
        m = json.loads(read(out, "manifest.json"))
        saved = sorted(p["file"] for p in m["pages"] if p["file"])
        self.assertEqual(saved, ["pages/about.md", "pages/index.md", "pages/orphan.md", "pages/products.md",
                                 "pages/products/alpha.md", "pages/products/beta.md"])
        self.assertEqual(m["counts"]["errors"], 0)
        self.assertEqual([s["reason"] for s in m["skipped"] if "private" in s["url"]], ["robots.txt"])
        self.assertTrue(any(s["url"].endswith("/moved") and "redirects to" in s["reason"] for s in m["skipped"]))
        self.assertEqual([d["url"] for d in m["documents"]], ["https://example.com/files/brochure.pdf"])
        self.assertEqual(m["discovery"]["found_by"], {"start": 1, "sitemap": 1, "links": 5})
        self.assertFalse(any("other.example.org" in u or u.endswith(".png") for u in c.fetcher.log))
        alpha = read(out, "pages/products/alpha.md")
        self.assertTrue(alpha.startswith("---\nurl: https://example.com/products/alpha\ntitle: \"Alpha\"\nlang: en\n"))
        self.assertIn("# Alpha\n\n## Overview\n\nAlpha is the first product.", alpha)
        self.assertIn("| Spec | Value |\n| --- | --- |\n| Weight | 2 kg |", alpha)
        self.assertNotIn("All rights reserved", alpha)
        self.assertIn("All rights reserved", read(out, "shared.md"))
        site_md = read(out, "site.md")
        self.assertEqual(site_md.count("\n===== ") + 1, 6)
        self.assertTrue(site_md.startswith("===== https://example.com/ | Home ====="))
        summary = c.summary()
        self.assertIn("pages saved: 6", summary)
        self.assertIn("blocked by robots.txt: 1", summary)
        self.assertIn("documents linked: 1 (pdf 1)", summary)

    def test_prefix_and_page_only(self):
        c, out = self.crawl(make_site(), "--prefix", "/products", start="https://example.com/products/")
        self.assertEqual(sorted(os.listdir(os.path.join(out, "pages"))), ["products", "products.md"])
        c, out = self.crawl(make_site(), "--page-only")
        self.assertEqual([p.url for p in c.pages], ["https://example.com/"])
        self.assertEqual(c.fetcher.log, ["https://example.com/robots.txt", "https://example.com/"])

    def test_depth_limit_is_reported_not_silent(self):
        c, _ = self.crawl(make_site(), "--no-sitemap", "--max-depth", "1")
        self.assertEqual(sorted(c.manifest()["beyond_max_depth"]),
                         ["https://example.com/products/alpha", "https://example.com/products/beta"])
        self.assertIn("more than --max-depth 1 links", c.summary())
        c, _ = self.crawl(make_site(), "--no-sitemap")
        self.assertEqual(c.manifest()["counts"]["beyond_max_depth"], 0)

    def test_proxy_refusal_gets_its_own_hint(self):
        class Refusing(FakeFetcher):
            def get(self, url, **kw):
                return ss.Resp(url, error="URLError: <urlopen error Tunnel connection failed: 403 not in allowed_domains>")
        c, _ = self.crawl(Refusing({}))
        self.assertIn("PROXY REFUSED", c.summary())
        self.assertIn("allowed_domains", c.summary())

    def test_max_pages_reports_what_is_left(self):
        c, _ = self.crawl(make_site(), "--max-pages", "2")
        self.assertEqual(len(c.pages), 2)
        self.assertIn("--max-pages 2 reached", c.stopped)
        self.assertIn("NOT FETCHED:", c.summary())
        self.assertGreater(c.manifest()["counts"]["not_fetched"], 0)

    def test_server_errors_get_a_second_pass_and_404s_are_reported(self):
        site = make_site()
        about = site["https://example.com/about"]
        site["https://example.com/about"] = [(503, "text/html", "busy"), about]
        del site["https://example.com/orphan"]
        c, out = self.crawl(site)
        self.assertTrue(os.path.exists(os.path.join(out, "pages", "about.md")))
        self.assertEqual([(e["url"], e["status"]) for e in c.errors], [("https://example.com/orphan", 404)])
        self.assertIn("ERRORS: 1 (404: 1)", c.summary())

    def test_duplicate_text_is_saved_once_and_plain_url_wins(self):
        site = make_site()
        site["https://example.com/"] = html("Home", f'<p>{LONG}</p><a href="/about?tab=team">Team</a><a href="/about">About</a>')
        site["https://example.com/about?tab=team"] = site["https://example.com/about"]
        c, out = self.crawl(site, "--no-sitemap")
        dupes = [(p.url, p.duplicate_of) for p in c.pages if p.duplicate_of]
        self.assertEqual(dupes, [("https://example.com/about?tab=team", "https://example.com/about")])

    def test_rerun_uses_the_cache(self):
        site = make_site()
        c, out = self.crawl(site)
        opts = ss.parse_args(["crawl", "https://example.com/", "--out", os.path.dirname(out), "--delay", "0"])
        offline = FakeFetcher({k: v for k, v in site.items() if "robots" in k or "sitemap" in k})
        again = ss.Crawl("https://example.com/", opts, fetcher=offline).run()
        self.assertEqual(len([p for p in again.pages if p.file]), 6)
        self.assertFalse(any(u.endswith("/about") for u in offline.log))

    def test_shell_page_is_flagged_then_rendered(self):
        site = {"https://example.com/": '<html><head><title>App</title></head><body><div id="root"></div></body></html>'}
        c, _ = self.crawl(site, "--no-sitemap")
        self.assertIn("SHELL pages", c.summary())
        self.assertIn("--render chrome", c.summary())
        rendered = f"<html><body><h1>Rendered</h1><p>{LONG}</p></body></html>"
        c, out = self.crawl(site, "--no-sitemap", "--render", f"cmd:printf '%s' '{rendered}' #{{url}}")
        self.assertEqual(c.pages[0].source, "rendered:cmd")
        self.assertIn("# Rendered", read(out, "pages/index.md"))
        self.assertNotIn("SHELL pages", c.summary())

    def test_a_shell_page_the_renderer_left_short_is_not_flagged(self):
        site = {"https://example.com/": '<html><head><title>App</title></head><body><div id="root"></div></body></html>'}
        c, _ = self.crawl(site, "--no-sitemap", "--render", "cmd:printf '%s' '<html><body></body></html>' #{url}")
        self.assertEqual(c.result()["reasons"], [])
        self.assertNotIn("SHELL pages", c.summary())
        self.assertIn("rendered and still short (nothing to do): 1", c.summary())

    def test_markdown_response_is_kept_as_is(self):
        site = {"https://example.com/": (200, "text/markdown", f"# Docs\n\nPlain markdown body. {LONG}\n\n[next](https://example.com/two)"),
                "https://example.com/two": (200, "text/markdown", f"# Two\n\nSecond page. {LONG} tail")}
        c, out = self.crawl(site, "--no-sitemap")
        self.assertEqual(sorted(p.title for p in c.pages), ["Docs", "Two"])
        self.assertIn("Plain markdown body.", read(out, "pages/index.md"))

    def test_reader_service_preamble_is_stripped(self):
        page = ss.markdown_page("https://example.com/x", "Title: My page\n\nURL Source: https://example.com/x\n\n"
                                "Warning: slow\n\nMarkdown Content:\n# Heading\n\nBody text here.\n")
        self.assertEqual((page.title, ss.render_blocks(page.blocks)), ("My page", "# Heading\n\nBody text here."))

    def test_markdown_drops_link_targets_unless_links_is_given(self):
        text = "# [Site](https://example.com/)\n\n*   [Next →](https://example.com/2) and [![Logo](https://example.com/l.png)](/)" \
               ' and ![chart](c.png "Chart")'
        page = ss.markdown_page("https://example.com/", text)
        self.assertEqual(ss.render_blocks(page.blocks), "# Site\n\n*   Next → and Logo and chart")
        self.assertEqual(page.title, "Site")
        self.assertEqual(page.links, ["https://example.com/", "https://example.com/2", "https://example.com/l.png"])
        kept = ss.markdown_page("https://example.com/", text, links=True)
        self.assertIn("[Next →](https://example.com/2)", ss.render_blocks(kept.blocks))

    def test_jina_is_asked_for_a_fresh_render(self):
        class Recording(FakeFetcher):
            def get(self, url, accept="", max_bytes=None, headers=None, quick=False):
                self.headers = headers
                return super().get(url, accept, max_bytes, headers, quick)

        f = Recording({"https://r.jina.ai/https://example.com/": (200, "text/plain", "# Page\n\nText")})
        self.assertEqual(ss.Renderer("jina", f).get("https://example.com/"), ("markdown", "# Page\n\nText"))
        self.assertEqual(f.headers.get("X-No-Cache"), "true")

    def test_llms_txt_is_saved_and_its_links_followed(self):
        site = make_site()
        site["https://example.com/llms.txt"] = (200, "text/plain", "# Example\n\n- [Hidden](https://example.com/hidden)\n"
                                                "- [Data](https://example.com/data/all.csv)\n")
        site["https://example.com/hidden"] = html("Hidden", f"<h1>Hidden</h1><p>Only llms.txt links here. {LONG} hid</p>")
        c, out = self.crawl(site)
        self.assertTrue(os.path.exists(os.path.join(out, "llms.txt")))
        self.assertTrue(os.path.exists(os.path.join(out, "pages", "hidden.md")))
        self.assertIn("https://example.com/data/all.csv", c.documents)
        self.assertIn("site publishes: llms.txt", c.summary())


SHELL_HTML = '<html><head><title>App</title></head><body><div id="root"></div></body></html>'
PROXY_ERROR = "URLError: <urlopen error Tunnel connection failed: 403 not in allowed_domains>"


def full_site():
    """make_site(), with no page short enough to count as a shell page."""
    site = make_site()
    site["https://example.com/products/"] = site["https://example.com/products/"].replace(
        "exist here today.", "exist here today. " + LONG)
    return site


def status_page(status):
    return (status, "text/html", f"<html>{status}</html>")


class NetworkFetcher(FakeFetcher):
    """A FakeFetcher where the URLs in `broken` get no HTTP status at all: {url: (error, cut)}."""

    def __init__(self, site, broken):
        super().__init__(site)
        self.broken = broken

    def get(self, url, **kw):
        if url in self.broken:
            self.requests += 1
            self.log.append(url)
            error, cut = self.broken[url]
            return ss.Resp(url, error=error, cut=cut)
        return super().get(url, **kw)


class OutDirTest(unittest.TestCase):
    def tmp(self):
        out = tempfile.mkdtemp(prefix="scrape-site-test-")
        self.addCleanup(shutil.rmtree, out, True)
        return out

    def crawl(self, site, *args, **kw):
        c, folder = crawl(site, *args, **kw)
        self.addCleanup(shutil.rmtree, os.path.dirname(folder), True)
        return c, folder


class ResultTest(OutDirTest):
    def result(self, site, *args, **kw):
        """result.json of one crawl, after checking that every `next` command can be run as printed."""
        c, out = self.crawl(site, *args, **kw)
        result = json.loads(read(out, "result.json"))
        self.assertEqual(result["reasons"], [n["reason"] for n in result["next"]])
        for entry in result["next"]:
            self.assertEqual(set(entry), {"reason", "needs", "say", "command"})
            self.assertTrue(entry["say"], entry)
            if entry["command"] is not None:
                argv = shlex.split(entry["command"])
                self.assertEqual(argv[:2], ["python3", ss.__file__])
                opts = ss.parse_args(argv[2:])
                self.assertEqual((opts.cmd, opts.urls, opts.out), ("crawl", [result["start"]], os.path.dirname(out)))
        return result

    def entry(self, result, reason):
        return next(n for n in result["next"] if n["reason"] == reason)

    def args_of(self, result, reason):
        return ss.parse_args(shlex.split(self.entry(result, reason)["command"])[2:])

    def test_complete_has_the_whole_contract(self):
        result = self.result(full_site())
        self.assertEqual(list(result), ["start", "out", "status", "reasons", "next", "scope", "steps", "counts",
                                        "content_sha256", "run"])
        self.assertEqual((result["status"], result["reasons"], result["next"]), ("complete", [], []))
        self.assertEqual(result["scope"], {"rule": "whole_host", "prefix": None, "known_urls": 7, "under_prefix": 7})
        self.assertEqual(result["steps"], [{"step": "crawl", "user_agent": "default", "saved": 6}])
        self.assertEqual(list(result["counts"]), ["saved", "words", "duplicates", "errors", "shell", "thin",
                                                  "not_fetched", "beyond_max_depth", "documents"])
        self.assertEqual((result["counts"]["saved"], result["counts"]["documents"]), (6, 1))
        self.assertRegex(result["content_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(list(result["run"]), ["generated", "seconds", "requests", "retried", "cut_responses",
                                               "from_cache"])

    def test_scope_with_a_prefix_is_explicit(self):
        result = self.result(full_site(), "--prefix", "/products", start="https://example.com/products/")
        self.assertEqual(result["scope"], {"rule": "explicit", "prefix": "/products", "known_urls": 3,
                                           "under_prefix": 3})

    def test_content_hash_covers_page_files_then_shared(self):
        c, out = self.crawl(full_site())
        files = sorted(p.file for p in c.pages if p.file) + ["shared.md"]
        want = hashlib.sha256()
        for name in files:
            with open(os.path.join(out, name), "rb") as f:
                data = f.read()
            want.update(f"{name}\0{len(data)}\0".encode() + data)
        self.assertEqual(json.loads(read(out, "result.json"))["content_sha256"], want.hexdigest())

    def test_proxy_refused_is_blocked_and_names_the_hosts(self):
        result = self.result(NetworkFetcher({}, {"https://example.com/": (PROXY_ERROR, False)}), "--no-sitemap")
        self.assertEqual((result["status"], result["reasons"]), ("blocked", ["proxy_refused"]))
        entry = self.entry(result, "proxy_refused")
        self.assertEqual(entry["needs"], "allowed_domains")
        self.assertIn("example.com and www.example.com", entry["say"])

    def test_robots_blocked_start(self):
        site = full_site()
        site["https://example.com/robots.txt"] = (200, "text/plain", "User-agent: *\nDisallow: /\n")
        result = self.result(site)
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["robots_blocked_start"]))
        self.assertEqual(self.entry(result, "robots_blocked_start")["needs"], "user_permission")
        self.assertTrue(self.args_of(result, "robots_blocked_start").ignore_robots)
        self.assertEqual(self.result(site, "--ignore-robots")["reasons"], ["errors_http"])  # /private/secret
        site["https://example.com/"] = status_page(403)
        result = self.result(site)
        self.assertEqual((result["status"], result["reasons"]), ("blocked", ["robots_blocked_start", "refused"]))

    def test_refused(self):
        for status in (401, 403, 406, 429, 451):
            site = full_site()
            site["https://example.com/about"] = status_page(status)
            result = self.result(site)
            self.assertEqual((result["status"], result["reasons"]), ("partial", ["refused"]), status)
            entry = self.entry(result, "refused")
            self.assertEqual((entry["needs"], entry["command"]), ("user_decision", None))
            self.assertIn("Firecrawl", entry["say"])
            self.assertIn("Fallbacks", entry["say"])
        result = self.result({"https://example.com/": status_page(403)}, "--no-sitemap")
        self.assertEqual((result["status"], result["reasons"]), ("blocked", ["refused"]))

    def test_network_errors(self):
        broken = {"https://example.com/about": ("TimeoutError: timed out", False)}
        result = self.result(NetworkFetcher(full_site(), broken))
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["errors_network"]))
        self.assertEqual(self.entry(result, "errors_network")["needs"], "rerun")
        self.assertEqual(self.args_of(result, "errors_network").max_pages, 300)
        broken = {"https://example.com/about": ("IncompleteRead: 1 of 9 bytes", True),
                  "https://example.com/orphan": ("RemoteDisconnected: closed", True),
                  "https://example.com/products/": ("TimeoutError: timed out", False)}
        result = self.result(NetworkFetcher(full_site(), broken))
        self.assertEqual(self.entry(result, "errors_network")["needs"], "sandbox_off")

    def test_rerun_command_keeps_the_cache(self):
        broken = {"https://example.com/about": ("TimeoutError: timed out", False)}
        result = self.result(NetworkFetcher(full_site(), broken), "--refresh")
        self.assertFalse(self.args_of(result, "errors_network").refresh)

    def test_http_errors_alone_do_not_make_a_crawl_partial(self):
        site = full_site()
        del site["https://example.com/orphan"]
        site["https://example.com/about"] = status_page(500)
        result = self.result(site)
        self.assertEqual((result["status"], result["reasons"]), ("complete", ["errors_http"]))
        entry = self.entry(result, "errors_http")
        self.assertEqual((entry["needs"], entry["command"]), ("none", None))
        self.assertIn("404: 1, 500: 1", entry["say"])

    def test_nothing_saved_without_a_refusal_is_failed(self):
        result = self.result({}, "--no-sitemap")
        self.assertEqual((result["status"], result["reasons"]), ("failed", ["errors_http"]))

    def test_second_drain_failures_keep_their_status(self):
        site = full_site()  # --no-sitemap: /products/alpha is found only after the slow retry of /products/
        site["https://example.com/products/"] = [status_page(503), site["https://example.com/products/"]]
        site["https://example.com/products/alpha"] = status_page(503)
        result = self.result(site, "--no-sitemap")
        self.assertEqual(result["reasons"], ["errors_http"])
        self.assertIn("503: 1", self.entry(result, "errors_http")["say"])

    def test_shell_pages_without_and_with_a_browser(self):
        site = {"https://example.com/": SHELL_HTML}
        for browser, needs in ((None, "install_browser"), ("/usr/bin/chromium", "sandbox_off")):
            with mock.patch.object(ss, "find_chrome", lambda: browser):
                result = self.result(site, "--no-sitemap")
            self.assertEqual((result["status"], result["reasons"]), ("partial", ["shell_pages"]))
            self.assertEqual(self.entry(result, "shell_pages")["needs"], needs)
            self.assertEqual(self.args_of(result, "shell_pages").render, "chrome")
        with mock.patch.object(ss, "find_chrome", lambda: None):
            result = self.result(site, "--no-sitemap", "--render", "cmd:false {url}")
        self.assertEqual(self.args_of(result, "shell_pages").render, "cmd:false {url}")

    def test_a_page_that_stays_short_after_rendering_is_not_left_unrendered(self):
        result = self.result({"https://example.com/": SHELL_HTML}, "--no-sitemap", "--render",
                             "cmd:echo '<html><body></body></html>' #{url}")
        self.assertEqual((result["counts"]["shell"], result["reasons"]), (1, []))

    def test_cap(self):
        result = self.result(full_site(), "--max-pages", "2")
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["not_fetched_cap"]))
        entry = self.entry(result, "not_fetched_cap")
        self.assertEqual(entry["needs"], "user_decision")
        self.assertEqual(entry["say"], f"{result['counts']['not_fetched']} more pages exist than the 2-page cap.")
        self.assertEqual(self.args_of(result, "not_fetched_cap").max_pages, 100)

    def test_cap_command_states_the_new_cap_even_when_it_is_the_default(self):
        links = "".join(f'<a href="/p{i}">p{i}</a>' for i in range(249))
        site = {"https://example.com/": html("Home", f"<p>{LONG}</p>{links}")}
        result = self.result(site, "--no-sitemap", "--max-pages", "1")
        self.assertIn("--max-pages 300", self.entry(result, "not_fetched_cap")["command"])

    def test_time_limit(self):
        c_opts = ["crawl", "https://example.com/", "--out", self.tmp(), "--delay", "0", "--workers", "1",
                  "--time-limit", "100", "--no-sitemap"]
        fetcher = FakeFetcher(full_site())
        c = ss.Crawl("https://example.com/", ss.parse_args(c_opts), fetcher=fetcher)
        get = fetcher.get

        def slow(url, **kw):  # the start page "takes" 1000 seconds
            if url == "https://example.com/":
                c.t0 -= 1000
            return get(url, **kw)

        fetcher.get = slow
        result = c.run().result()
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["not_fetched_time"]))
        entry = self.entry(result, "not_fetched_time")
        self.assertEqual(entry["needs"], "rerun")
        self.assertEqual(ss.parse_args(shlex.split(entry["command"])[2:]).time_limit, 100)

    def test_depth(self):
        result = self.result(full_site(), "--no-sitemap", "--max-depth", "1")
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["beyond_max_depth"]))
        self.assertEqual(self.entry(result, "beyond_max_depth")["needs"], "rerun")
        self.assertEqual(self.args_of(result, "beyond_max_depth").max_depth, 2)

    def test_documents_that_fail_to_download(self):
        result = self.result(full_site(), "--docs")
        self.assertEqual((result["status"], result["reasons"]), ("partial", ["docs_failed"]))
        self.assertEqual(self.entry(result, "docs_failed")["needs"], "rerun")
        self.assertTrue(self.args_of(result, "docs_failed").docs)

    def test_reasons_keep_the_fixed_order(self):
        site = full_site()
        site["https://example.com/about"] = status_page(403)
        del site["https://example.com/orphan"]
        broken = {"https://example.com/products/": ("TimeoutError: timed out", False)}
        result = self.result(NetworkFetcher(site, broken), "--docs", "--max-pages", "4")
        self.assertEqual(result["reasons"], ["refused", "errors_network", "errors_http", "not_fetched_cap",
                                             "docs_failed"])

    def test_commands_rebuild_the_options(self):
        argv = ["crawl", "https://example.com/a b", "--out", "my out", "--prefix", "/a", "--include", "x|y",
                "--exclude=-print$", "--subdomains", "--no-sitemap", "--max-depth", "3", "--delay", "1.5",
                "--browser-ua", "--render", "cmd:lynx -dump '{url}'", "--docs", "--json", "--workers", "2"]
        opts = ss.parse_args(argv)
        again = ss.parse_args(ss.option_argv(opts, "https://example.com/a b"))
        self.assertEqual(vars(again), vars(opts))
        custom = ss.parse_args(["crawl", "https://example.com/", "--user-agent", "me/1.0"])
        self.assertEqual(ss.parse_args(ss.option_argv(custom, "https://example.com/")).user_agent, "me/1.0")


class MainTest(OutDirTest):
    def main(self, site, urls, *args):
        out = self.tmp()
        stdout = io.StringIO()
        with mock.patch.object(ss, "Fetcher", lambda **kw: FakeFetcher(site)), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
            code = ss.main(["crawl", *urls, "--out", out, "--delay", "0", "--no-sitemap", *args])
        return code, stdout.getvalue(), out

    def test_summary_then_result_line(self):
        code, text, out = self.main(full_site(), ["https://example.com/"])
        self.assertEqual(code, 0)
        self.assertIn("== example.com ==", text)
        path = os.path.join(out, "example.com", "result.json")
        self.assertEqual(text.strip().splitlines()[-1], f"RESULT complete [] -> {path}")

    def test_exit_codes(self):
        for site, args, want, line in (
                (full_site(), ["--max-pages", "2"], 3, "RESULT partial [not_fetched_cap]"),
                ({"https://example.com/": status_page(403)}, [], 4, "RESULT blocked [refused]"),
                ({}, [], 5, "RESULT failed [errors_http]")):
            code, text, _ = self.main(site, ["https://example.com/"], *args)
            self.assertEqual(code, want, text)
            self.assertIn(line, text)

    def test_several_sites_exit_with_the_highest_code(self):
        site = full_site()
        site["https://blocked.example/"] = status_page(403)
        code, text, _ = self.main(site, ["https://blocked.example/", "https://example.com/"])
        self.assertEqual(code, 4)
        self.assertEqual([line.split()[1] for line in text.splitlines() if line.startswith("RESULT ")],
                         ["blocked", "complete"])

    def test_json_prints_result_json_and_nothing_else(self):
        code, text, out = self.main(full_site(), ["https://example.com/"], "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text), json.loads(read(os.path.join(out, "example.com"), "result.json")))

    def test_usage_errors_stay_2(self):
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            ss.main(["crawl"])
        self.assertEqual(caught.exception.code, 2)


class StableOutputTest(OutDirTest):
    def site(self):
        """Everything that could differ between runs: errors, redirects, a flaky page, CRLF, documents."""
        b = "https://example.com"
        site = full_site()
        site[b + "/"] = html("Home", f'<h1>Welcome</h1><p>{LONG}</p>'
                                     + "".join(f'<a href="/{n}">{n}</a>' for n in
                                               ("flaky", "z-gone", "a-gone", "crlf", "plain", "about", "moved"))
                                     + '<a href="/files/z.pdf">Z</a><a href="/files/a.pdf">A</a>')
        flaky = html("Flaky", f'<p>Answers on the second try. {LONG}</p><a href="/flaky-child">child</a>')
        site[b + "/flaky"] = [status_page(503), flaky]
        site[b + "/flaky-child"] = html("Child", f"<p>Linked from the flaky page. {LONG} kid</p>")
        site[b + "/about"] = html("About", f'<h1>About us</h1><p>We make things. {LONG}</p><a href="/about-child">x</a>')
        site[b + "/about-child"] = html("About child", f"<p>Linked from about. {LONG} ab</p>")
        site[b + "/crlf"] = html("CRLF", f"<pre>one\r\ntwo\rthree</pre><p>{LONG} crlf</p>").replace("><", ">\r\n<")
        site[b + "/plain"] = (200, "text/markdown", f"# Plain\r\n\r\nWindows line\r\nendings {LONG}\r\n")
        return site

    def files(self, folder):
        found = {}
        for root, _, names in os.walk(os.path.join(folder, "pages")):
            for name in names:
                path = os.path.join(root, name)
                with open(path, "rb") as f:
                    found[os.path.relpath(path, folder)] = f.read()
        for name in ("site.md", "shared.md"):
            with open(os.path.join(folder, name), "rb") as f:
                found[name] = f.read()
        return found

    def run_twice(self, *args):
        out = self.tmp()
        runs = []
        for stamp in ("first", "second"):
            fetcher = FakeFetcher(self.site())
            opts = ss.parse_args(["crawl", "https://example.com/", "--out", out, "--delay", "0", *args])
            with mock.patch.object(ss.time, "strftime", lambda *a: stamp):
                ss.Crawl("https://example.com/", opts, fetcher=fetcher).run()
            folder = os.path.join(out, "example.com")
            manifest, result = (json.loads(read(folder, n)) for n in ("manifest.json", "result.json"))
            runs.append((self.files(folder), manifest, result, fetcher.log))
        return runs

    def test_the_second_run_gives_the_same_bytes(self):
        for args in ((), ("--max-pages", "8", "--workers", "2")):
            (files1, m1, r1, _), (files2, m2, r2, log2) = self.run_twice(*args)
            self.assertEqual(sorted(files1), sorted(files2), args)
            for name in files1:
                self.assertEqual(files1[name], files2[name], (name, args))
            self.assertEqual(r1["content_sha256"], r2["content_sha256"])
            self.assertNotEqual(m1["run"]["generated"], m2["run"]["generated"])
            self.assertGreater(m2["run"]["from_cache"], 0)
            for data in (m1, m2, r1, r2):
                del data["run"]
            self.assertEqual(m1, m2, args)
            self.assertEqual(r1, r2, args)
            self.assertEqual({p["url"] for p in m1["pages"]} & set(log2), set(), "saved pages come from the cache")

    def test_a_page_that_answered_late_keeps_its_place_in_the_second_run(self):
        b = "https://example.com"

        def page(name, *links):
            return f"<html><body><p>{name} {LONG}</p>" + "".join(f'<a href="/{x}">{x}</a>' for x in links)

        out = self.tmp()
        saved = []
        for _ in range(2):  # /flaky fails once; unless the cache remembers that, run 2 reads its links earlier
            site = {b + "/": page("home", "flaky", "b"), b + "/flaky": [status_page(503), page("flaky", "f1")],
                    b + "/b": page("b", "b1"), b + "/b1": page("b1"), b + "/f1": page("f1")}
            opts = ss.parse_args(["crawl", b + "/", "--out", out, "--delay", "0", "--workers", "1",
                                  "--max-pages", "4", "--no-sitemap"])
            c = ss.Crawl(b + "/", opts, fetcher=FakeFetcher(site)).run()
            saved.append(([p.url for p in c.pages], c.manifest()["not_fetched"], c.result()["content_sha256"]))
        self.assertEqual(saved[0], saved[1])
        self.assertEqual(saved[0][1], [b + "/f1"])

    def test_volatile_values_live_only_under_run(self):
        c, out = self.crawl(full_site())
        manifest = json.loads(read(out, "manifest.json"))
        self.assertEqual(list(manifest["run"]), ["generated", "seconds", "requests", "retried", "cut_responses",
                                                 "from_cache"])
        for key in manifest["run"]:
            self.assertNotIn(key, manifest)
            self.assertNotIn(key, manifest["counts"])
        self.assertEqual(manifest["run"], json.loads(read(out, "result.json"))["run"])
        self.assertIn(f"requests: {manifest['run']['requests']}", c.summary())

    def test_lists_are_sorted_by_url(self):
        site = self.site()
        c, out = self.crawl(site, "--max-pages", "8", "--no-sitemap")
        m = json.loads(read(out, "manifest.json"))
        c, out = self.crawl(self.site(), "--max-depth", "0", "--no-sitemap")
        deep = json.loads(read(out, "manifest.json"))
        for rows in (m["errors"], m["skipped"], m["documents"]):
            urls = [row["url"] for row in rows]
            self.assertEqual(urls, sorted(urls))
        self.assertEqual(m["not_fetched"], sorted(m["not_fetched"]))
        self.assertEqual(deep["beyond_max_depth"], sorted(deep["beyond_max_depth"]))
        self.assertEqual([d["url"][-5:] for d in m["documents"]], ["a.pdf", "z.pdf"])

    def test_fetch_order_and_found_by_do_not_depend_on_thread_timing(self):
        b = "https://example.com"

        def page(name, *links):
            return f"<html><body><p>{name} {LONG}</p>" + "".join(f'<a href="/{x}">{x}</a>' for x in links)

        site = {b + "/": page("home", "a", "b"), b + "/a": page("a", "a1", "shared"),
                b + "/b": page("b", "b1", "shared"), b + "/a1": page("a1"), b + "/b1": page("b1"),
                b + "/shared": page("shared")}

        def run(slow):
            class Delayed(FakeFetcher):
                def get(self, url, **kw):
                    if url == b + slow:
                        time.sleep(0.05)
                    return super().get(url, **kw)

            c, _ = self.crawl(Delayed(site), "--no-sitemap", "--max-pages", "5")
            return [(p.url, p.depth, p.found_by) for p in c.pages], c.manifest()["not_fetched"]

        self.assertEqual(run("/a"), run("/b"))
        self.assertEqual(run("/a")[1], [b + "/b1"])


def urls(*paths, host="https://example.com"):
    return [host + p for p in paths]


def filler(n, folder="/other"):
    return urls(*(f"{folder}/{i}" for i in range(n)))


class ScopeRuleTest(unittest.TestCase):
    def rule(self, path, known, max_pages=300, prefix=None):
        return ss.choose_scope("https://example.com" + path, known, max_pages, prefix)

    def test_root_like_paths(self):
        for path in ("", "/", "/en", "/en/", "/index.html", "/products", "/en/home", "/en/HOME", "/en/index.php",
                     "/fr/accueil.html", "/en/start/", "/en/Welcome", "/en/default.PHP"):
            self.assertTrue(ss.is_root_like(path), path)
        for path in ("/en/products", "/en/homes", "/en/home/x", "/a/b/c", "/en/home.pdf", "/home/page"):
            self.assertFalse(ss.is_root_like(path), path)

    def test_worked_examples_from_measured_sites(self):
        self.assertEqual(self.rule("/", filler(86)), ("whole_host", None))           # realizemed.com
        self.assertEqual(self.rule("/en/home", filler(87)), ("whole_host", None))    # aquilab.com
        self.assertEqual(self.rule("/", filler(32)), ("whole_host", None))           # xinapse.com
        path = "/en/products/software/mim-software"                                  # gehealthcare.com
        known = urls(path, *(f"{path}/{i}" for i in range(33))) + filler(8000)
        self.assertEqual(self.rule(path, known), ("start_path", path))

    def test_a_prefix_given_wins(self):
        self.assertEqual(self.rule("/a/b", filler(10), prefix="/x"), ("explicit", "/x"))
        self.assertEqual(self.rule("/a/b", filler(900), prefix="/x"), ("explicit", "/x"))

    def test_a_host_that_fits_under_the_cap_is_crawled_whole(self):
        self.assertEqual(self.rule("/a/b/c", filler(300)), ("whole_host", None))
        self.assertEqual(self.rule("/a/b/c", filler(301))[0], "parent_folder")

    def test_large_host_with_a_root_like_start(self):
        for path in ("/", "/en", "/products/"):
            self.assertEqual(self.rule(path, filler(900)), ("whole_host", None), path)
        self.assertEqual(self.rule("/en/home", filler(900)), ("locale_root", "/en/"))
        self.assertEqual(self.rule("/fr/accueil.html", filler(900)), ("locale_root", "/fr/"))

    def test_a_page_with_enough_under_it_is_the_prefix(self):
        known = urls("/en/products", "/en/products/a", "/en/products/b") + filler(900)
        self.assertEqual(self.rule("/en/products", known), ("start_path", "/en/products"))

    def test_a_leaf_page_widens_to_its_folder_at_most_two_levels_up(self):
        leaf = "/a/b/c/leaf"
        siblings = urls(leaf, "/a/b/c/x", "/a/b/c/y") + filler(900)
        self.assertEqual(self.rule(leaf, siblings), ("parent_folder", "/a/b/c/"))
        cousins = urls(leaf, "/a/b/d", "/a/b/e") + filler(900)
        self.assertEqual(self.rule(leaf, cousins), ("parent_folder", "/a/b/"))
        far = urls(leaf, "/a/x", "/a/y") + filler(900)
        self.assertEqual(self.rule(leaf, far), ("parent_folder", "/a/b/"))  # never a third level
        self.assertEqual(self.rule("/en/leaf", urls("/en/leaf") + filler(900)), ("parent_folder", "/en/"))  # not "/"
        self.assertEqual(self.rule("/a/b/", urls("/a/b/") + filler(900)), ("parent_folder", "/a/"))


def fake_renderer(pages=None, starts=True):
    """ss.Renderer with only its process call replaced: `pages` is {url: HTML after JavaScript}. `starts=False` is a
    browser that is installed but cannot run. Jina mode stays real, so it goes through the fake fetcher."""
    pages = pages or {}

    class FakeRenderer(ss.Renderer):
        asked: list = []

        def _get(self, url):
            if self.mode == "jina":
                return super()._get(url)
            self.asked.append(url)
            if not starts:
                raise RuntimeError("Operation not permitted")
            if url.startswith("data:"):
                return "html", "<html><head></head><body><p>ok</p></body></html>"
            return ("html", pages[url]) if url in pages else None

    return FakeRenderer


class UAFetcher(FakeFetcher):
    """Refuses the URLs in `browser_only` unless the browser User-Agent is sent. `agents` logs who asked for what."""

    def __init__(self, site, browser_only, status=403):
        super().__init__(site)
        self.browser_only, self.status, self.agents = set(browser_only), status, []

    def get(self, url, **kw):
        self.agents.append((url, "browser" if self.ua == ss.UA_BROWSER else "default"))
        if url in self.browser_only and self.ua != ss.UA_BROWSER:
            self.requests += 1
            self.log.append(url)
            return ss.Resp(url, url, self.status, {}, b"no", error=f"HTTP {self.status}")
        return super().get(url, **kw)


B = "https://example.com"


def text_page(name, *links):
    """A page with enough words not to be a shell page, and words no other page has."""
    words = " ".join(f"{name}{i}" for i in range(60))
    return (f'<!doctype html><html><head><title>{name}</title></head><body><main><h1>{name}</h1><p>{words}</p>'
            + "".join(f'<a href="{x}">{x}</a>' for x in links) + "</main></body></html>")


def sitemap(*paths):
    return (200, "text/xml", "<urlset>" + "".join(f"<url><loc>{B}{p}</loc></url>" for p in paths) + "</urlset>")


def own_page_site():
    """full_site() where /moved is its own page, so nothing but /about itself gives /about."""
    site = full_site()
    site[B + "/moved"] = text_page("moved")
    return site


class AutoCase(OutDirTest):
    def auto(self, site, *args, start=B + "/", browser=None, renderer=None, out=None):
        """`auto` through main() with a fake fetcher and no real browser.
        Returns (exit code, result.json, host folder, fetcher)."""
        out = out or self.tmp()
        fetcher = site if isinstance(site, FakeFetcher) else FakeFetcher(site)
        self.renderer = renderer or fake_renderer()
        stdout, stderr = io.StringIO(), io.StringIO()

        def make_fetcher(ua=ss.UA_DEFAULT, **kw):
            fetcher.ua = ua
            return fetcher

        with mock.patch.object(ss, "Fetcher", make_fetcher), \
                mock.patch.object(ss, "find_chrome", lambda: browser), \
                mock.patch.object(ss, "Renderer", self.renderer), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ss.main(["auto", start, "--out", out, "--delay", "0", "--workers", "2", *args])
        self.stdout, self.stderr = stdout.getvalue(), stderr.getvalue()
        folder = os.path.join(out, "example.com")
        result = json.loads(read(folder, "result.json"))
        self.assertEqual(result["reasons"], [n["reason"] for n in result["next"]])
        for entry in result["next"]:
            if entry["command"] is not None:
                opts = ss.parse_args(shlex.split(entry["command"])[2:])
                self.assertEqual((opts.cmd, opts.urls, opts.out), ("auto", [result["start"]], out))
        return code, result, folder, fetcher

    def entry(self, result, reason):
        return next(n for n in result["next"] if n["reason"] == reason)

    def steps(self, result):
        return [s["step"] for s in result["steps"]]

    def saved(self, folder):
        return sorted(p["url"][len(B):] for p in json.loads(read(folder, "manifest.json"))["pages"] if p["file"])


class AutoCliTest(unittest.TestCase):
    def test_auto_takes_the_crawl_options_but_decides_rendering_itself(self):
        opts = ss.parse_args(["auto", B, "--max-pages", "7", "--prefix", "/a", "--hosted-ok", "--docs"])
        self.assertEqual((opts.cmd, opts.urls, opts.max_pages, opts.prefix, opts.hosted_ok, opts.render,
                          opts.render_all, opts.extra_urls, opts.ignore_robots),
                         ("auto", [B], 7, "/a", True, None, False, [], False))
        for flag in (["--render", "chrome"], ["--render-all"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                ss.parse_args(["auto", B, *flag])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ss.parse_args(["crawl", B, "--hosted-ok"])

    def test_auto_commands_rebuild_the_options(self):
        opts = ss.parse_args(["auto", B + "/", "--out", "my out", "--hosted-ok", "--browser-ua", "--max-depth", "3"])
        again = ss.parse_args(ss.option_argv(opts, B + "/", render="chrome"))  # auto has no --render to write
        self.assertEqual(vars(again), vars(opts))


class AutoRefusedTest(AutoCase):
    def test_a_refused_start_page_restarts_with_the_browser_user_agent(self):
        site = full_site()
        fetcher = UAFetcher(site, [u for u in site if "robots" not in u])
        code, result, folder, _ = self.auto(fetcher)
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["steps"], [{"step": "restart_browser_ua", "tried": 1, "saved": 1},
                                           {"step": "crawl", "user_agent": "browser", "saved": 6}])
        self.assertFalse(any("private" in u for u in fetcher.log), "robots.txt is still obeyed")
        # the only default-User-Agent requests are the first look: robots.txt, discovery and the start page
        first_browser = [ua for _, ua in fetcher.agents].index("browser")
        self.assertEqual({ua for _, ua in fetcher.agents[first_browser:]}, {"browser"})

    def test_a_start_page_refused_either_way_is_blocked(self):
        code, result, _, fetcher = self.auto({B + "/": status_page(403)})
        self.assertEqual((code, result["status"], result["reasons"]), (4, "blocked", ["refused"]))
        self.assertEqual(result["steps"], [{"step": "restart_browser_ua", "tried": 1, "saved": 0},
                                           {"step": "crawl", "user_agent": "browser", "saved": 0}])
        self.assertEqual(fetcher.log.count(B + "/"), 2)
        say = self.entry(result, "refused")["say"]
        self.assertIn("Firecrawl", say)
        self.assertNotIn("--browser-ua", say)

    def test_a_rate_limited_start_page_counts_as_refused(self):
        code, result, _, _ = self.auto(UAFetcher(full_site(), [B + "/"], status=429))
        self.assertEqual((code, self.steps(result)), (0, ["restart_browser_ua", "crawl"]))

    def test_refused_pages_are_tried_with_the_browser_user_agent_and_their_links_followed(self):
        site = own_page_site()
        site[B + "/about"] = text_page("about", "/about-child")
        site[B + "/about-child"] = text_page("child")
        fetcher = UAFetcher(site, [B + "/about"])
        code, result, folder, _ = self.auto(fetcher)
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["steps"], [{"step": "crawl", "user_agent": "default", "saved": 6},
                                           {"step": "retry_browser_ua", "tried": 1, "saved": 2}])
        self.assertEqual(result["counts"]["saved"], 8)
        self.assertIn("/about-child", self.saved(folder))
        self.assertEqual([ua for url, ua in fetcher.agents if url == B + "/about"], ["default", "browser"])
        self.assertEqual(fetcher.ua, ss.UA_DEFAULT)

    def test_a_user_agent_that_was_chosen_is_not_replaced(self):
        for flags, agent in ((["--browser-ua"], "browser"), (["--user-agent", "me/1.0"], "custom")):
            code, result, _, _ = self.auto({B + "/": status_page(403)}, *flags)
            self.assertEqual((code, self.steps(result)), (4, ["crawl"]), flags)
            self.assertEqual(result["steps"][0]["user_agent"], agent)

    def test_a_start_page_robots_disallows_gets_no_recovery(self):
        site = {B + "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /\n"), B + "/": status_page(403)}
        code, result, _, fetcher = self.auto(site, browser="/fake/chrome", renderer=fake_renderer({B + "/": html("x", LONG)}))
        self.assertEqual((code, result["reasons"]), (4, ["robots_blocked_start", "refused"]))
        self.assertEqual((self.steps(result), fetcher.log.count(B + "/")), (["crawl"], 1))
        self.assertEqual([u for u in self.renderer.asked if not u.startswith("data:")], [])


class AutoRetryTest(AutoCase):
    def flaky_site(self, failures, status=503):
        site = own_page_site()
        site[B + "/about"] = [status_page(status)] * failures + [site[B + "/about"]]
        return site

    def test_a_page_that_fails_twice_then_works(self):
        code, result, folder, fetcher = self.auto(self.flaky_site(2))
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["steps"][1:], [{"step": "retry_failed", "pass": 1, "tried": 1, "saved": 1}])
        self.assertIn("/about", self.saved(folder))

    def test_a_second_pass_follows_a_first_that_saved_something(self):
        site = self.flaky_site(2)
        site[B + "/orphan"] = [status_page(500)] * 3 + [site[B + "/orphan"]]
        code, result, _, _ = self.auto(site)
        self.assertEqual((code, result["reasons"]), (0, []))
        self.assertEqual(result["steps"][1:], [{"step": "retry_failed", "pass": 1, "tried": 2, "saved": 1},
                                               {"step": "retry_failed", "pass": 2, "tried": 1, "saved": 1}])

    def test_a_pass_that_saves_nothing_new_is_the_last(self):
        code, result, _, fetcher = self.auto(self.flaky_site(99))
        self.assertEqual((code, result["reasons"]), (0, ["errors_http"]))
        self.assertEqual(result["steps"][1:], [{"step": "retry_failed", "pass": 1, "tried": 1, "saved": 0}])
        self.assertEqual(fetcher.log.count(B + "/about"), 3)

    def test_a_network_error_is_retried_and_a_proxy_refusal_is_not(self):
        fetcher = NetworkFetcher(full_site(), {B + "/about": ("TimeoutError: timed out", False)})
        code, result, _, _ = self.auto(fetcher)
        self.assertEqual((code, result["reasons"], fetcher.log.count(B + "/about")), (3, ["errors_network"], 3))
        self.assertEqual(self.entry(result, "errors_network")["needs"], "rerun")
        fetcher = NetworkFetcher({}, {B + "/": (PROXY_ERROR, False)})
        code, result, _, _ = self.auto(fetcher, "--no-sitemap")
        self.assertEqual((code, result["reasons"], self.steps(result)), (4, ["proxy_refused"], ["crawl"]))

    def test_the_time_limit_stops_the_recoveries(self):
        out = self.tmp()
        site = self.flaky_site(2)

        class Slow(FakeFetcher):
            def get(self, url, **kw):
                if url == B + "/about" and self.log.count(url) == 1:  # the slow retry "takes" 1000 seconds
                    self.crawl.t0 -= 1000
                return super().get(url, **kw)

        fetcher = Slow(site)
        real = ss.Crawl.__init__

        def init(crawl, *a, **kw):
            real(crawl, *a, **kw)
            fetcher.crawl = crawl

        with mock.patch.object(ss.Crawl, "__init__", init):
            code, result, _, _ = self.auto(fetcher, "--time-limit", "100", out=out)
        self.assertEqual((code, result["reasons"]), (3, ["errors_http", "not_fetched_time"]))
        self.assertEqual((self.steps(result), fetcher.log.count(B + "/about")), (["crawl"], 2))


def app_page(title="App"):
    return f'<html><head><title>{title}</title></head><body><div id="root"></div></body></html>'


def shell_site():
    return {B + "/": app_page(), B + "/one": app_page(), B + "/two": app_page()}


def shell_rendered():
    return {B + "/": text_page("home", "/one"), B + "/one": text_page("one", "/two"), B + "/two": text_page("two")}


class AutoRenderTest(AutoCase):
    def test_shell_pages_are_rendered_and_their_links_followed(self):
        code, result, folder, _ = self.auto(shell_site(), browser="/fake/chrome",
                                            renderer=fake_renderer(shell_rendered()))
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(self.saved(folder), ["/", "/one", "/two"])
        self.assertEqual(result["steps"], [{"step": "crawl", "user_agent": "default", "saved": 3},
                                           {"step": "render_shell", "renderer": "chrome", "tried": 3, "saved": 3}])
        self.assertTrue(self.renderer.asked[0].startswith("data:text/html,<p>ok</p>"))

    def test_without_a_browser_shell_pages_ask_for_one(self):
        code, result, _, fetcher = self.auto(shell_site())
        self.assertEqual((code, result["status"], result["reasons"]), (3, "partial", ["shell_pages"]))
        entry = self.entry(result, "shell_pages")
        self.assertEqual(entry["needs"], "install_browser")
        self.assertIn("--hosted-ok", entry["say"])
        self.assertEqual((self.renderer.asked, self.steps(result)), ([], ["crawl"]))
        self.assertTrue(all(u.startswith(B) for u in fetcher.log), "no other host without --hosted-ok")
        self.assertNotIn("--render", self.stdout)

    def test_a_browser_that_cannot_start_asks_for_the_sandbox_off(self):
        code, result, _, fetcher = self.auto(shell_site(), browser="/fake/chrome",
                                             renderer=fake_renderer(shell_rendered(), starts=False))
        self.assertEqual((code, result["reasons"]), (3, ["shell_pages"]))
        self.assertEqual(self.entry(result, "shell_pages")["needs"], "sandbox_off")
        self.assertEqual(len(self.renderer.asked), 1, "only the self-test")
        self.assertIn("headless Chrome did not start", self.stderr)
        self.assertNotIn("render failed for data:", self.stderr, "the self-test's error text reads like a crash")
        self.assertTrue(all(u.startswith(B) for u in fetcher.log))

    def test_hosted_ok_falls_back_to_jina(self):
        jina = {"https://r.jina.ai/" + url: (200, "text/plain", f"# {url[len(B):] or 'home'}\n\n{LONG} {url}\n")
                for url in shell_site()}
        for browser, renderer in ((None, fake_renderer()), ("/fake/chrome", fake_renderer(starts=False))):
            code, result, _, fetcher = self.auto(dict(shell_site(), **jina), "--hosted-ok", browser=browser,
                                                 renderer=renderer)
            self.assertIn("https://r.jina.ai/" + B + "/", fetcher.log)
            self.assertEqual(result["steps"][-1], {"step": "render_shell", "renderer": "jina", "tried": 1, "saved": 1})

    def test_hosted_ok_keeps_a_browser_that_works(self):
        _, result, _, fetcher = self.auto(shell_site(), "--hosted-ok", browser="/fake/chrome",
                                          renderer=fake_renderer(shell_rendered()))
        self.assertEqual(result["steps"][-1]["renderer"], "chrome")
        self.assertTrue(all(u.startswith(B) for u in fetcher.log))

    def thin_page(self):
        menu = "".join(f"<li>menu entry number {i}</li>" for i in range(20))
        return f'<html><head><title>Thin</title></head><body><nav><ul>{menu}</ul></nav><div id="root"><p>Wait</p></div></body></html>'

    def test_a_thin_page_with_app_markers_keeps_a_much_longer_render(self):
        long = " ".join(f"grown{i}" for i in range(200))
        rendered = {B + "/": f'<html><body><main><p>{long}</p><a href="/more">more</a></main></body></html>'}
        site = {B + "/": self.thin_page(), B + "/more": text_page("more")}
        code, result, folder, _ = self.auto(site, browser="/fake/chrome", renderer=fake_renderer(rendered))
        self.assertEqual((code, result["reasons"], result["counts"]["thin"]), (0, [], 0))
        self.assertIn("grown199", read(folder, "pages/index.md"))
        self.assertEqual(self.saved(folder), ["/", "/more"])
        self.assertEqual(result["steps"], [{"step": "crawl", "user_agent": "default", "saved": 0},
                                           {"step": "render_thin", "renderer": "chrome", "tried": 1, "saved": 2}])

    def test_a_render_that_adds_little_is_not_kept(self):
        rendered = {B + "/": self.thin_page().replace("Wait", "Wait a little longer please")}
        _, result, folder, _ = self.auto({B + "/": self.thin_page()}, browser="/fake/chrome",
                                         renderer=fake_renderer(rendered))
        self.assertNotIn("longer", read(folder, "pages/index.md"))
        self.assertEqual(result["steps"][-1], {"step": "render_thin", "renderer": "chrome", "tried": 1, "saved": 0})

    def test_pages_still_refused_are_rendered_but_a_block_page_is_not_kept(self):
        site = own_page_site()
        site[B + "/about"] = status_page(403)
        site[B + "/orphan"] = status_page(403)
        rendered = {B + "/about": text_page("about", "/about-child"),
                    B + "/orphan": text_page("Access Denied")}
        site[B + "/about-child"] = text_page("child")
        code, result, folder, _ = self.auto(site, browser="/fake/chrome", renderer=fake_renderer(rendered))
        self.assertEqual((code, result["reasons"]), (3, ["refused"]))
        self.assertIn("1 page(s)", self.entry(result, "refused")["say"])
        self.assertEqual(self.steps(result), ["crawl", "retry_browser_ua", "render_refused"])
        self.assertEqual(result["steps"][-1], {"step": "render_refused", "renderer": "chrome", "tried": 2, "saved": 2})
        self.assertIn("/about-child", self.saved(folder))
        self.assertNotIn("/orphan", self.saved(folder))


class FakeSiteTest(AutoCase):
    """Five sites modelled on the patterns measured on real ones."""

    def test_static_site_with_a_complete_sitemap_and_llms_txt(self):
        paths = ["/", "/services", "/about", "/contact"]
        site = {B + p: text_page(p.strip("/") or "home", *paths) for p in paths}
        site[B + "/robots.txt"] = (200, "text/plain", f"User-agent: *\nsitemap: {B}/sitemap.xml\n")
        site[B + "/sitemap.xml"] = sitemap(*paths)
        site[B + "/llms.txt"] = (200, "text/plain", f"# Example\n\n- [About]({B}/about)\n")
        code, result, folder, _ = self.auto(site)
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["scope"], {"rule": "whole_host", "prefix": None, "known_urls": 4, "under_prefix": 4})
        self.assertEqual(self.saved(folder), sorted(paths))
        self.assertTrue(os.path.exists(os.path.join(folder, "llms.txt")))

    def two_language_site(self):
        en = ["/en/home", "/en/products", "/en/contact"]
        fr = ["/fr/accueil", "/fr/produits"]
        site = {B + p: text_page(p.replace("/", "-"), *en, "/fr/accueil") for p in en}
        site.update({B + p: text_page(p.replace("/", "-"), *fr) for p in fr})
        site[B + "/sitemap.xml"] = sitemap(*en)
        return site, en, fr

    def test_two_language_site_whose_sitemap_lists_one_language(self):
        site, en, fr = self.two_language_site()
        code, result, folder, _ = self.auto(site, start=B + "/en/home")
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["scope"], {"rule": "whole_host", "prefix": None, "known_urls": 4, "under_prefix": 4})
        self.assertEqual(self.saved(folder), sorted(en + fr))

    def test_the_same_site_larger_than_the_cap_keeps_to_the_start_language(self):
        site, en, fr = self.two_language_site()
        site[B + "/sitemap.xml"] = sitemap(*en, *fr)
        code, result, folder, fetcher = self.auto(site, "--max-pages", "4", start=B + "/en/home")
        self.assertEqual((code, result["reasons"]), (0, []))
        self.assertEqual(result["scope"], {"rule": "locale_root", "prefix": "/en/", "known_urls": 5,
                                           "under_prefix": 3})
        self.assertEqual(self.saved(folder), sorted(en))
        self.assertFalse(any("/fr/" in u for u in fetcher.log))

    def test_large_host_with_a_deep_start_url(self):
        section = "/en/products/software/mim"
        under = [section] + [f"{section}/{i}" for i in range(20)]
        site = {B + p: text_page(p.replace("/", "-"), section + "/0", "/en/other/1", "/") for p in under}
        site[B + "/sitemap.xml"] = sitemap(*under, *(f"/en/other/{i}" for i in range(1000 - len(under))))
        code, result, folder, fetcher = self.auto(site, start=B + section)
        self.assertEqual((code, result["status"], result["reasons"]), (0, "complete", []))
        self.assertEqual(result["scope"], {"rule": "start_path", "prefix": section, "known_urls": 1001,
                                           "under_prefix": 21})  # 1,000 from the sitemap and "/" from the start page
        self.assertEqual(self.saved(folder), sorted(under))
        self.assertEqual(fetcher.log.count(B + "/sitemap.xml"), 1)
        self.assertFalse(any("/other/" in u for u in fetcher.log))
        manifest = json.loads(read(folder, "manifest.json"))
        self.assertEqual(manifest["scope"]["prefix"], section)
        self.assertEqual(manifest["discovery"]["found_by"], {"start": 1, "sitemap": 20})
        self.assertIn(f"scope: start_path, {section} (21 of 1,001 known URLs)", self.stdout)

    def test_wordpress_site_with_a_section_no_sitemap_lists(self):
        listed = [f"/page-{i}" for i in range(6)]
        posts = [f"/post-{i}" for i in range(4)]
        hidden = [f"/resources/{i}" for i in range(4)]
        site = {B + p: text_page(p.replace("/", "-"), *hidden) for p in ["/"] + listed + posts}
        site.update({B + p: text_page(p.replace("/", "-")) for p in hidden})
        site[B + "/wp-sitemap.xml"] = sitemap("/", *listed)
        api = B + "/wp-json/wp/v2/"
        site[api + "types"] = (200, "application/json", json.dumps({"post": {"rest_base": "posts"}}))
        site[api + "posts?per_page=100&page=1&_fields=link"] = (
            200, "application/json", json.dumps([{"link": B + p} for p in posts]))
        code, result, folder, _ = self.auto(site, "--max-pages", "12")
        self.assertEqual((code, result["status"], result["reasons"]), (3, "partial", ["not_fetched_cap"]))
        self.assertEqual(result["scope"], {"rule": "whole_host", "prefix": None, "known_urls": 15,
                                           "under_prefix": 15})
        self.assertEqual((result["counts"]["saved"], result["counts"]["not_fetched"]), (12, 3))
        entry = self.entry(result, "not_fetched_cap")
        self.assertEqual(entry["needs"], "user_decision")
        self.assertEqual(ss.parse_args(shlex.split(entry["command"])[2:]).max_pages, 100)

    def test_javascript_shell_site(self):
        for browser, code, status, reasons in (("/fake/chrome", 0, "complete", []),
                                               (None, 3, "partial", ["shell_pages"])):
            got, result, _, _ = self.auto(shell_site(), browser=browser, renderer=fake_renderer(shell_rendered()))
            self.assertEqual((got, result["status"], result["reasons"]), (code, status, reasons))
            self.assertEqual(result["scope"], {"rule": "whole_host", "prefix": None, "known_urls": 1 if not browser else 2,
                                               "under_prefix": 1 if not browser else 2})


class AutoScopeTest(AutoCase):
    def test_a_prefix_given_is_explicit(self):
        _, result, folder, _ = self.auto(full_site(), "--prefix", "/products", start=B + "/products/")
        self.assertEqual((result["scope"]["rule"], result["scope"]["prefix"]), ("explicit", "/products"))
        self.assertEqual(self.saved(folder), ["/products/", "/products/alpha", "/products/beta"])

    def test_a_start_page_that_moved_scopes_to_where_it_went(self):
        under = ["/new/place", "/new/place/a", "/new/place/b"]
        site = {B + p: text_page(p.replace("/", "-"), *under) for p in under}
        site[B + "/old/place"] = (200, "text/html", site[B + "/new/place"], B + "/new/place")
        site[B + "/sitemap.xml"] = sitemap(*under, *(f"/x/{i}" for i in range(20)))
        _, result, folder, _ = self.auto(site, "--max-pages", "10", start=B + "/old/place")
        self.assertEqual((result["scope"]["rule"], result["scope"]["prefix"]), ("start_path", "/new/place"))
        self.assertEqual(self.saved(folder), sorted(under))


class AutoDetailTest(AutoCase):
    def test_narrowing_forgets_what_it_dropped(self):
        # "/en" is outside "/en/" and "/en/" is inside it, though both are the same page
        site = {B + "/en/home": text_page("home", "/en/", "/en/a"), B + "/en/": text_page("en"),
                B + "/en/a": text_page("a"), B + "/sitemap.xml": sitemap("/en", "/fr/1", "/fr/2")}
        site[B + "/en/home"] = [site[B + "/en/home"]]
        _, result, folder, _ = self.auto(site, "--max-pages", "3", start=B + "/en/home")
        self.assertEqual(result["scope"]["rule"], "locale_root")
        self.assertEqual(self.saved(folder), ["/en/", "/en/a", "/en/home"])

    def test_a_jina_error_page_is_not_kept(self):
        error = (200, "text/plain", f"Title: x\n\nURL Source: {B}/\n\nWarning: Target URL returned error 403\n\n"
                                    f"Markdown Content:\n{LONG}\n")
        _, result, folder, _ = self.auto({B + "/": app_page(), "https://r.jina.ai/" + B + "/": error}, "--hosted-ok")
        self.assertEqual(result["reasons"], ["shell_pages"])
        self.assertNotIn("word59", read(folder, "site.md"))


class AutoStableOutputTest(AutoCase):
    def check(self, make, *args, **kw):
        """Run twice over the same responses and the same raw/; everything but `run` must match."""
        out = self.tmp()
        runs = []
        for stamp in ("first", "second"):
            with mock.patch.object(ss.time, "strftime", lambda *a: stamp):
                code, result, folder, fetcher = self.auto(make(), *args, out=out, **kw)
            manifest = json.loads(read(folder, "manifest.json"))
            del manifest["run"]
            run = result.pop("run")
            runs.append((code, result, manifest, read(folder, "site.md"), fetcher.log, run))
        for first, second in zip(runs[0][:4], runs[1][:4]):
            self.assertEqual(first, second)
        saved = {p["url"] for p in runs[0][2]["pages"]}
        return saved, runs[1][4]

    def test_pages_that_worked_on_a_later_pass(self):
        def make():
            site = own_page_site()  # --max-pages: the order links are queued in decides what fits
            site[B + "/about"] = [status_page(503)] * 2 + [text_page("about", "/about-child")]
            site[B + "/about-child"] = text_page("child")
            site[B + "/orphan"] = [status_page(503)] * 3 + [site[B + "/orphan"]]
            return site

        for args in ((), ("--max-pages", "8")):
            saved, log = self.check(make, *args)
            self.assertEqual(saved & set(log), set(), "saved pages come from the cache")

    def test_pages_found_late_that_worked_on_a_recovery_pass(self):
        def make():
            return {B + "/": [text_page("home", "/a")], B + "/a": [status_page(503), text_page("a", "/b", "/c")],
                    B + "/b": [status_page(503), text_page("b", "/d")], B + "/c": text_page("c"),
                    B + "/d": text_page("d")}

        saved, log = self.check(make, "--no-sitemap")
        self.assertEqual(len(saved), 5)
        self.assertEqual(saved & set(log), set())

    def test_pages_that_needed_the_browser_user_agent(self):
        def make():
            site = own_page_site()
            site[B + "/about"] = text_page("about", "/about-child")
            site[B + "/about-child"] = text_page("child")
            return UAFetcher(site, [B + "/about"])

        saved, log = self.check(make)
        self.assertEqual(saved & set(log), set())

    def test_a_site_that_needed_the_browser_user_agent_from_the_start(self):
        saved, log = self.check(lambda: UAFetcher(full_site(), [u for u in full_site() if "robots" not in u]))
        self.assertEqual(saved & set(log), set())

    def test_rendered_pages(self):
        saved, log = self.check(shell_site, browser="/fake/chrome", renderer=fake_renderer(shell_rendered()))
        self.assertEqual(saved & set(log), set())

    def test_refused_and_thin_pages_that_were_rendered(self):
        grown = " ".join(f"grown{i}" for i in range(200))
        menu = "".join(f"<li>menu entry number {i}</li>" for i in range(20))
        thin = f'<html><body><nav><ul>{menu}</ul></nav><div id="root"><p>Wait</p></div></body></html>'

        def make():
            return {B + "/": text_page("home", "/locked", "/thin"), B + "/locked": status_page(403), B + "/thin": thin}

        rendered = {B + "/locked": text_page("locked"), B + "/thin": f"<html><body><p>{grown}</p></body></html>"}
        saved, log = self.check(make, browser="/fake/chrome", renderer=fake_renderer(rendered))
        self.assertEqual(len(saved), 3)
        self.assertNotIn(B + "/thin", log)

    def test_crawl_still_reads_what_auto_cached_after_a_recovery(self):
        out = self.tmp()
        self.auto(UAFetcher(own_page_site(), [B + "/about"]), out=out)
        c = ss.Crawl(B + "/", ss.parse_args(["crawl", B + "/", "--out", out, "--delay", "0"]),
                     fetcher=UAFetcher(own_page_site(), [B + "/about"])).run()
        self.assertEqual((c.errors, c.result()["status"]), ([], "complete"))
        self.assertNotIn(B + "/about", c.fetcher.log)
        _, result, _, fetcher = self.auto(UAFetcher(own_page_site(), [B + "/about"]), "--browser-ua", out=out)
        self.assertEqual((result["reasons"], B + "/about" in fetcher.log), ([], False))


if __name__ == "__main__":
    unittest.main()
