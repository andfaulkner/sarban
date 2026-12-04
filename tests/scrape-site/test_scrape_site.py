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


if __name__ == "__main__":
    unittest.main()
