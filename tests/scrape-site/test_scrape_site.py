#!/usr/bin/env python3
"""Unit tests for .claude/skills/scrape-site/scripts/scrape_site.py. No network: a fake fetcher serves a dict."""
import gzip
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
