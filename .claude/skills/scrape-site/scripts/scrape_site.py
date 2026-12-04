#!/usr/bin/env python3
"""Save all the text of a website as markdown files. No LLM, no dependencies.

    scrape_site.py auto URL [URL...]    # the whole job, no choices to make
    scrape_site.py probe URL            # what the site offers, and a suggested command
    scrape_site.py crawl URL [URL...]   # fetch every page in scope and write the text

`auto` is `crawl` plus a fixed rule for the scope (the whole host, or the start URL's section when the host is
larger than --max-pages) and fixed recoveries: refused pages with a browser User-Agent, two more passes over failed
pages, and a local headless browser for JavaScript pages (r.jina.ai only with --hosted-ok). robots.txt is obeyed.

`crawl` finds pages from robots.txt sitemaps, the WordPress REST API, llms.txt
and by following links, then writes under <out>/<host>/:

    pages/<path>.md   one file per page (front matter + markdown text)
    site.md           every page in one file; `grep -n '^===== '` lists them
    shared.md         text repeated across pages (menus, footers), stored once
    manifest.json     every URL: saved, skipped, failed, not fetched, documents
    result.json       status, why it is short of complete, and the command to run next
    raw/              gzipped HTML cache, so a re-run costs no requests

Exit code of `auto` and `crawl`: 0 complete, 3 partial, 4 blocked, 5 failed (2 is a usage error);
with several sites, the highest. A second run over the same responses writes the same
bytes: only the "run" key of the two JSON files differs.

Pages whose HTML holds almost no text (JavaScript apps) are flagged as "shell"
pages; --render chrome|jina|cmd:... fetches those through a browser instead.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import gzip
import hashlib
import heapq
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from collections import Counter
from html.parser import HTMLParser

UA_DEFAULT = "Mozilla/5.0 (compatible; scrape-site/1.0; text archiver)"
UA_BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ROBOTS_NAME = "scrape-site"

TRACKING = re.compile(r"^(utm_\w+|gclid|fbclid|msclkid|mc_cid|mc_eid|_hsenc|_hsmi|hsCtaTracking|"
                      r"igshid|yclid|_ga|_gl|ref_src)$", re.I)
BAD_URL = re.compile(r"""["\\<>{}|^`]|%22|%5C""", re.I)  # broken hrefs: quotes, backslashes, templates
ASSET_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".tif", ".tiff", ".avif",
             ".css", ".js", ".mjs", ".map", ".woff", ".woff2", ".ttf", ".eot", ".otf",
             ".mp4", ".webm", ".mov", ".avi", ".mp3", ".wav", ".ogg", ".m4a", ".m4v",
             ".zip", ".gz", ".tar", ".tgz", ".rar", ".7z", ".exe", ".dmg", ".pkg", ".msi", ".deb", ".rpm",
             ".iso", ".jar", ".bin", ".apk", ".ics", ".vcf"}
DOC_EXT = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".csv", ".json", ".txt", ".md",
           ".rtf", ".odt", ".epub", ".xml"}
DEFAULT_EXCLUDE = (r"(/wp-json/|/wp-admin/|/wp-login|/xmlrpc\.php|/feed/?$|/cdn-cgi/|/trackback/?$|"
                   r"[?&](replytocom|share|print|add-to-cart|orderby|sort|filter[\w-]*|s|q|search)=|"
                   r"/(cart|checkout|login|logout|signin|sign-in|my-account)(/|$))")
SHELL_MARKERS = re.compile(
    r"""id=["'](root|app|__next|__nuxt|___gatsby|svelte)["']|ng-version=|data-reactroot|__NEXT_DATA__|"""
    r"""window\.__NUXT__|<noscript>[^<]{0,200}(enable|requires?|need)[^<]{0,40}javascript""", re.I)
WP_SKIP_TYPES = {"attachment", "nav_menu_item", "wp_block", "wp_template", "wp_template_part",
                 "wp_navigation", "wp_global_styles", "wp_font_family", "wp_font_face"}
SKIP_LINK = re.compile(r"skip to (the )?(main )?(content|navigation|footer)\.?", re.I)
HOME_PAGE = re.compile(r"(home|index|accueil|start|welcome|default)(\.(html|php))?", re.I)
BLOCK_PAGE = re.compile(r"access denied|forbidden|unauthorized|just a moment|attention required|captcha|"
                        r"are you (a )?(human|robot)|verify you are|too many requests|request blocked", re.I)
JINA_ERROR = re.compile(r"(?m)^Warning: Target URL returned error")
CHROME_PATHS = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
CHROME_NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
                "brave-browser"]
RETRYABLE = (0, 429, 500, 502, 503, 504)
REFUSED_STATUS = (401, 403, 406, 429, 451)
REFUSALS = {"proxy_refused", "robots_blocked_start", "refused"}  # with nothing saved: "blocked", not "failed"
EXIT_CODES = {"complete": 0, "partial": 3, "blocked": 4, "failed": 5}
SCRIPT_PATH = sys.argv[0] if __name__ == "__main__" else __file__  # the script, as `next` commands name it
GLUE_AFTER = set(".!?:;)]\"\u201d\u2019")
BR = "\ue000"
WS = re.compile(r"[ \t\r\n\f\v\u00a0\u200b\u200c\u200d\ufeff]+")
WORD = re.compile(r"\w+", re.U)


PROXY_HINT = ("PROXY REFUSED the host: this is the network sandbox, not the site. In Claude Code, list the site's "
              "hosts (with and without www.) in the Bash call's allowed_domains and run the command again.")


def proxy_refused(error: str | None) -> bool:
    return "Tunnel connection failed" in (error or "")


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ── URLs ────────────────────────────────────────────────────────────────────

def clean_url(href: str, base: str | None = None) -> str:
    """Absolute http(s) URL with no fragment and no tracking parameters, or ''."""
    if not href:
        return ""
    href = re.sub(r"[\t\r\n]", "", href.strip())
    if href.startswith(("#", "javascript:", "mailto:", "tel:", "data:", "sms:", "blob:")) or BAD_URL.search(href):
        return ""
    try:
        if base:
            href = urllib.parse.urljoin(base, href)
        p = urllib.parse.urlsplit(href)
        port = p.port
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    netloc = p.hostname.lower() + (f":{port}" if port and port not in (80, 443) else "")
    query = "&".join(kv for kv in p.query.split("&") if kv and not TRACKING.match(kv.split("=")[0]))
    path = re.sub(r"/{2,}", "/", p.path).replace(" ", "%20") or "/"
    return urllib.parse.urlunsplit((p.scheme, netloc, path, query, ""))


def bare_host(url: str) -> str:
    host = urllib.parse.urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def url_key(url: str) -> str:
    """Identity of a page: ignores scheme, www., trailing slash, index.html, query order."""
    p = urllib.parse.urlsplit(url)
    path = re.sub(r"/(index|default)\.(html?|php|aspx?)$", "/", p.path).rstrip("/")
    query = "&".join(sorted(p.query.split("&"))) if p.query else ""
    return bare_host(url) + path + ("?" + query if query else "")


def url_ext(url: str) -> str:
    return os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower()


def page_file(url: str) -> str:
    """Relative file for a page: /a/b/ -> a/b.md, / -> index.md."""
    p = urllib.parse.urlsplit(url)
    path = re.sub(r"\.(html?|php|aspx?|jsp)$", "", urllib.parse.unquote(p.path).strip("/"))
    parts = [re.sub(r"[^\w.\-]+", "-", seg, flags=re.U).strip("-.")[:80] or "_"
             for seg in path.split("/") if seg]
    if not parts:
        parts = ["index"]
    if p.query:
        parts[-1] += "_q-" + hashlib.sha1(p.query.encode()).hexdigest()[:8]
    return "/".join(parts[:12]) + ".md"


def is_root_like(path: str) -> bool:
    """A start path that means "the site", not one part of it: /, /en, /en/home."""
    segs = [s for s in path.split("/") if s]
    return len(segs) <= 1 or (len(segs) == 2 and bool(HOME_PAGE.fullmatch(segs[1])))


def choose_scope(start: str, known: list[str], max_pages: int, prefix: str | None = None) -> tuple[str, str | None]:
    """`auto`'s scope rule: (rule, path prefix or None for the whole host). `known` is the URLs discovery found."""
    if prefix:
        return "explicit", prefix
    if len(known) <= max_pages:
        return "whole_host", None
    path = urllib.parse.urlsplit(start).path or "/"
    segs = [s for s in path.split("/") if s]
    if is_root_like(path):
        return ("locale_root", f"/{segs[0]}/") if len(segs) == 2 else ("whole_host", None)
    paths = [urllib.parse.urlsplit(u).path for u in known]

    def enough(folder: str) -> bool:
        return sum(p.startswith(folder) for p in paths) >= 3

    if enough(path):
        return "start_path", path
    for up in range(1, min(2, len(segs) - 1) + 1):  # a parent folder, at most two levels up, never "/"
        folder = "/" + "/".join(segs[:-up]) + "/"
        if enough(folder):
            break
    return "parent_folder", folder


class Scope:
    """Which URLs belong to this crawl."""

    def __init__(self, start: str, prefix: str | None = None, include: str | None = None,
                 exclude: str | None = None, subdomains: bool = False, max_variants: int = 5):
        self.start = start
        self.host = bare_host(start)
        self.prefix = prefix
        self.include = re.compile(include) if include else None
        self.exclude = re.compile(exclude) if exclude else None
        self.default_exclude = re.compile(DEFAULT_EXCLUDE, re.I)
        self.subdomains = subdomains
        self.max_variants = max_variants
        self.variants: Counter = Counter()
        self.lock = threading.Lock()
        start_path = urllib.parse.urlsplit(start).path
        self.start_dir = start_path[: start_path.rfind("/") + 1] or "/"

    def same_site(self, url: str) -> bool:
        host = bare_host(url)
        return host == self.host or (self.subdomains and host.endswith("." + self.host))

    def allows(self, url: str) -> bool:
        if not url or not self.same_site(url):
            return False
        if url_key(url) == url_key(self.start):
            return True
        p = urllib.parse.urlsplit(url)
        segs = [s for s in p.path.split("/") if s]
        if len(url) > 300 or len(segs) > 12 or (segs and max(Counter(segs).values()) >= 3):
            return False  # crawler traps: calendars, recursive relative links
        if self.prefix and not p.path.startswith(self.prefix):
            return False
        tail = p.path + ("?" + p.query if p.query else "")
        if self.default_exclude.search(tail) or (self.exclude and self.exclude.search(url)):
            return False
        if self.include and not self.include.search(url):
            return False
        return True

    def take_variant(self, url: str) -> bool:
        """Cap how many query-string variants of one path are crawled."""
        p = urllib.parse.urlsplit(url)
        if not p.query:
            return True
        with self.lock:
            self.variants[p.path] += 1
            return self.variants[p.path] <= self.max_variants

    def rank(self, url: str) -> int:
        """0 for URLs under the start URL's folder, 1 for the rest of the site."""
        return 0 if urllib.parse.urlsplit(url).path.startswith(self.start_dir) else 1


# ── Fetching ────────────────────────────────────────────────────────────────

class Resp:
    def __init__(self, url, final=None, status=0, headers=None, body=b"", error=None, cut=False):
        self.url, self.final, self.status, self.cut = url, final or url, status, cut
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.body, self.error = body, error

    @property
    def ctype(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    def text(self) -> str:
        m = re.search(r"charset=([\w\-]+)", self.headers.get("content-type", ""), re.I)
        enc = m.group(1) if m else None
        if not enc:
            m = re.search(rb"""<meta[^>]+charset=["']?([\w\-]+)""", self.body[:4096], re.I)
            enc = m.group(1).decode("ascii", "replace") if m else "utf-8"
        try:
            return self.body.decode(enc, "replace")
        except LookupError:
            return self.body.decode("utf-8", "replace")


class Fetcher:
    """urllib GET with a global rate limit, retries and gzip. Thread-safe."""

    def __init__(self, ua=UA_DEFAULT, timeout=25, delay=0.25, retries=3, max_bytes=15_000_000):
        self.ua, self.timeout, self.delay, self.retries, self.max_bytes = ua, timeout, delay, retries, max_bytes
        self.base_delay = delay
        self.lock = threading.Lock()
        self.next_at = 0.0
        self.requests = 0
        self.retried = 0  # extra attempts after a failure
        self.cut = 0      # responses cut off mid-body
        self.opener = urllib.request.build_opener()

    def _wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next_at)
            self.next_at = at + self.delay
            self.requests += 1
        if at > now:
            time.sleep(at - now)

    def get(self, url: str, accept: str = "text/html,application/xhtml+xml,*/*;q=0.8",
            max_bytes: int | None = None, headers: dict | None = None, quick: bool = False) -> Resp:
        """GET with retries. quick=True gives up at once on a timeout, so one hanging URL cannot
        stall a batch; the crawl retries those pages at the end."""
        resp = Resp(url, error="not attempted")
        for attempt in range(self.retries + 1):
            self._wait()
            resp = self._once(url, accept, max_bytes or self.max_bytes, headers)
            if resp.status not in RETRYABLE:
                with self.lock:  # healthy: drift back to the configured pace
                    self.delay = max(self.base_delay, self.delay * 0.9)
                break
            if attempt == self.retries or (quick and resp.status == 0 and not resp.cut):
                break
            with self.lock:
                self.retried += 1
                self.cut += resp.cut
            if resp.cut:  # connection dropped mid-response (flaky proxy or network): retry at once
                time.sleep(0.3)
                continue
            if attempt == 0:
                with self.lock:  # the server is struggling or throttling: slow every worker down
                    self.delay = min(max(self.delay * 1.5, 0.5), 2.0)
            pause = 1.5 * (attempt + 1) ** 2
            try:
                pause = min(float(resp.headers.get("retry-after", pause)), 20.0)
            except ValueError:
                pass
            time.sleep(pause)
        return resp

    def _once(self, url, accept, max_bytes, headers) -> Resp:
        hdrs = {"User-Agent": self.ua, "Accept": accept, "Accept-Encoding": "gzip, deflate"}
        hdrs.update(headers or {})
        try:
            with self.opener.open(urllib.request.Request(url, headers=hdrs), timeout=self.timeout) as r:
                body = r.read(max_bytes + 1)
                length = r.headers.get("Content-Length")
                if length and length.isdigit() and len(body) < min(int(length), max_bytes):
                    # read(n) returns a short body without raising when the connection is cut
                    return Resp(url, error=f"IncompleteRead: {len(body)} of {length} bytes", cut=True)
                return Resp(url, r.geturl(), r.status, dict(r.headers), self._inflate(body, r.headers))
        except urllib.error.HTTPError as e:
            try:
                body = self._inflate(e.read(200_000), e.headers)
            except Exception:
                body = b""
            return Resp(url, url, e.code, dict(e.headers or {}), body, error=f"HTTP {e.code}")
        except Exception as e:  # URLError, timeout, SSL, cut connection, bad gzip...
            name = type(e).__name__
            cut = name in ("IncompleteRead", "RemoteDisconnected", "ConnectionResetError", "BadGzipFile",
                           "EOFError", "error") or "RemoteDisconnected" in str(e) or "reset by peer" in str(e)
            return Resp(url, error=f"{name}: {e}"[:200], cut=cut)

    @staticmethod
    def _inflate(body: bytes, headers) -> bytes:
        """Undo Content-Encoding. A truncated stream raises, so the caller retries."""
        enc = (headers.get("Content-Encoding") or "").lower()
        if "gzip" in enc:
            return gzip.decompress(body)
        if "deflate" in enc:
            try:
                return zlib.decompress(body)
            except zlib.error:
                return zlib.decompress(body, -zlib.MAX_WBITS)
        return body


class RawCache:
    """One gzip file per fetched URL: a JSON meta line, then the body."""

    def __init__(self, folder: str | None, refresh: bool = False):
        self.folder, self.refresh = folder, refresh
        if folder:
            os.makedirs(folder, exist_ok=True)

    def _path(self, key: str) -> str:
        return os.path.join(self.folder, hashlib.sha1(key.encode()).hexdigest()[:20] + ".gz")

    def get(self, key: str):
        if not self.folder or self.refresh:
            return None
        try:  # newline="": a page must read back with the line endings it was served with
            with gzip.open(self._path(key), "rt", encoding="utf-8", newline="") as f:
                meta = json.loads(f.readline())
                return meta, f.read()
        except (OSError, ValueError, EOFError):
            return None

    def put(self, key: str, meta: dict, text: str) -> None:
        if not self.folder:
            return
        tmp = self._path(key) + f".{threading.get_ident()}.tmp"
        with gzip.open(tmp, "wt", encoding="utf-8", newline="") as f:
            f.write(json.dumps(meta) + "\n" + text)
        os.replace(tmp, self._path(key))


# ── Discovery: robots.txt, sitemaps, WordPress, llms.txt ────────────────────

class DiscoveryCache:
    """A fetcher for discovery files that keeps their answers in raw/, so a second run counts the same
    URLs and picks the same scope. Network errors, 5xx and refusals are not kept: they are asked again."""

    def __init__(self, fetcher, cache: RawCache):
        self.fetcher, self.cache = fetcher, cache

    def get(self, url: str, **kw) -> Resp:
        key = "discovery:" + url
        got = self.cache.get(key)
        if got:
            meta, text = got
            status = meta["status"]
            return Resp(url, meta["final"], status, {"Content-Type": meta["ctype"]}, text.encode("latin-1"),
                        error=None if status == 200 else f"HTTP {status}")
        r = self.fetcher.get(url, **kw)
        if r.status and r.status not in RETRYABLE and r.status not in REFUSED_STATUS:
            # latin-1 turns any bytes into text and back unchanged (sitemaps may be gzipped)
            self.cache.put(key, {"url": url, "final": r.final, "status": r.status,
                                 "ctype": r.headers.get("content-type", "")}, r.body.decode("latin-1"))
        return r


def origin_of(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def looks_like_html(text: str) -> bool:
    head = text[:600].lower()
    return "<html" in head or "<!doctype html" in head


def load_robots(fetcher, origin: str):
    """(parser or None, [sitemap urls], crawl delay or None). A missing robots.txt allows everything."""
    r = fetcher.get(origin + "/robots.txt", accept="text/plain,*/*;q=0.5")
    if r.status != 200 or looks_like_html(r.text()):
        return None, [], None
    text = r.text()
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    sitemaps = [clean_url(u) for u in re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", text)]
    try:
        delay = rp.crawl_delay(ROBOTS_NAME)
    except Exception:
        delay = None
    return rp, [s for s in sitemaps if s], delay


def read_sitemaps(fetcher, urls: list[str], max_files: int = 60, max_urls: int = 50_000,
                  failed: list | None = None):
    """Follow sitemap indexes. Returns (page urls, files read, files left unread).
    A file that fails with a network error or a 5xx gets one more try at the end; the URLs of
    files that still fail are added to `failed`."""
    queue, seen, pages, read = list(urls), set(), [], 0
    again: list[str] = []  # failed once: tried again when the queue is empty
    second: set[str] = set()
    while (queue or again) and read < max_files and len(pages) < max_urls:
        if not queue:
            queue, again = again, []
            second.update(queue)
        sm = queue.pop(0)
        if sm in seen and sm not in second:
            continue
        seen.add(sm)
        r = fetcher.get(sm, accept="application/xml,text/xml,*/*;q=0.5", max_bytes=60_000_000)
        body = r.body
        if r.status == 200 and body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except Exception:  # a cut-off download
                r = Resp(sm, error="bad gzip", cut=True)
        if r.status != 200:
            if r.status in RETRYABLE and sm not in second:
                again.append(sm)
            elif r.status in RETRYABLE and failed is not None:
                failed.append(sm)
            continue
        second.discard(sm)
        text = body.decode("utf-8", "replace")
        locs = [urllib.parse.unquote(m) if "%3A%2F" in m else m
                for m in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", text)]
        locs = [clean_url(l.replace("&amp;", "&")) for l in locs]
        if "<sitemapindex" in text:
            read += 1
            queue.extend(l for l in locs if l and l not in seen)
        elif "<urlset" in text:
            read += 1
            pages.extend(l for l in locs if l)
        elif not looks_like_html(text) and "<" not in text[:200]:  # plain list of URLs
            read += 1
            pages.extend(u for u in (clean_url(l) for l in text.split()) if u)
    return pages[:max_urls], read, len([q for q in queue if q not in seen or q in second]) + len(again)


def wordpress_urls(fetcher, origin: str, cap: int = 5000):
    """Page links from the WordPress REST API, or ([], {}) when the site has none."""
    r = fetcher.get(origin + "/wp-json/wp/v2/types", accept="application/json")
    if r.status != 200:
        return [], {}
    try:
        types = json.loads(r.text())
    except ValueError:
        return [], {}
    if not isinstance(types, dict):
        return [], {}
    urls, counts = [], {}
    for name, info in types.items():
        base = isinstance(info, dict) and info.get("rest_base")
        if not base or name in WP_SKIP_TYPES:
            continue
        for page in range(1, 51):
            r = fetcher.get(f"{origin}/wp-json/wp/v2/{base}?per_page=100&page={page}&_fields=link",
                            accept="application/json")
            try:
                rows = json.loads(r.text()) if r.status == 200 else []
            except ValueError:
                rows = []
            links = [clean_url(x.get("link", "")) for x in rows if isinstance(x, dict)]
            links = [l for l in links if l]
            urls.extend(links)
            counts[name] = counts.get(name, 0) + len(links)
            if len(rows) < 100 or len(urls) >= cap:
                break
    return urls[:cap], {k: v for k, v in counts.items() if v}


def load_llms(fetcher, origin: str):
    """{name: text} for llms.txt / llms-full.txt that exist and are not an HTML error page."""
    found = {}
    for name in ("llms.txt", "llms-full.txt"):
        r = fetcher.get(f"{origin}/{name}", accept="text/markdown,text/plain,*/*;q=0.5")
        if r.status == 200 and r.body and not looks_like_html(r.text()) and r.ctype.startswith("text/"):
            found[name] = r.text()
    return found


# ── HTML → blocks → markdown ────────────────────────────────────────────────

SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "canvas", "object", "select",
             "math", "datalist", "audio", "video", "map"}
VOID_TAGS = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed",
             "track", "param"}
BLOCK_TAGS = {"p", "div", "section", "article", "main", "header", "footer", "nav", "aside", "li", "ul",
              "ol", "h1", "h2", "h3", "h4", "h5", "h6", "table", "thead", "tbody", "tfoot", "tr", "td",
              "th", "caption", "blockquote", "pre", "dl", "dt", "dd", "figure", "figcaption", "form",
              "fieldset", "address", "details", "summary", "body", "html", "button", "label", "title",
              "head", "dialog", "menu", "hgroup", "center"}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
CHROME_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary"}
CONTENT_TAGS = {"article", "main", "section"}
# A new <li> closes an open <li> in the same list, a <td> an open cell, and so on.
AUTOCLOSE = {"li": ({"li"}, {"ul", "ol", "menu"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}),
             "tr": ({"tr", "td", "th"}, {"table"}), "td": ({"td", "th"}, {"tr", "table"}),
             "th": ({"td", "th"}, {"tr", "table"}), "option": ({"option"}, {"select"})}


class Block:
    __slots__ = ("kind", "text", "chrome", "level", "ordered", "first", "tbl", "row", "col")

    def __init__(self, kind, text, chrome=False, level=0, ordered=False, first=False, tbl=0, row=0, col=0):
        self.kind, self.text, self.chrome, self.level = kind, text, chrome, level
        self.ordered, self.first, self.tbl, self.row, self.col = ordered, first, tbl, row, col

    @property
    def key(self) -> str:
        return WS.sub(" ", self.text).strip().lower()


class Extractor(HTMLParser):
    """Turn one HTML document into text blocks plus its title, meta and links."""

    def __init__(self, base: str, links: bool = False, alt: bool = True):
        super().__init__(convert_charrefs=True)
        self.base, self.want_links, self.want_alt = base, links, alt
        self.stack: list[list] = []  # [tag, is_skip, is_chrome]
        self.skip = self.chrome = self.pre = 0
        self.buf: list[str] = []
        self.blocks: list[Block] = []
        self.title: str | None = None
        self.in_title = False
        self.meta: dict[str, str] = {}
        self.lang = ""
        self.canonical = ""
        self.links: list[str] = []
        self.json_blobs: list[str] = []
        self.capture: list[str] | None = None
        self.lists: list[list] = []  # [ordered, next number]
        self.li_pending: list[bool] = []
        self.tables: list[dict] = []
        self.table_seq = 0
        self.anchor: list | None = None  # [buf index, href]

    # -- tags
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"]
        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name and a.get("content") and name not in self.meta:
                self.meta[name] = a["content"].strip()
            return
        if tag == "link":
            if "canonical" in a.get("rel", "").lower() and a.get("href"):
                self.canonical = clean_url(a["href"], self.base)
            return
        if tag == "base":
            if a.get("href"):
                self.base = urllib.parse.urljoin(self.base, a["href"])
            return
        if tag in VOID_TAGS:
            if self.skip:
                return
            if tag == "br":
                self.buf.append(BR)
            elif tag == "hr":
                self.flush()
            elif tag == "img" and self.want_alt:
                alt = WS.sub(" ", a.get("alt", "")).strip()
                if len(alt) >= 3 and not re.search(r"\.(png|jpe?g|gif|svg|webp)$", alt, re.I):
                    self.buf.append(f" [image: {alt}] ")
            elif tag == "area" and a.get("href"):
                self._link(a["href"])
            return
        if tag in AUTOCLOSE:
            closes, stops = AUTOCLOSE[tag]
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] in stops:
                    break
                if self.stack[i][0] in closes:
                    self._pop_to(i)
                    break
        elif tag in BLOCK_TAGS and self.stack and self.stack[-1][0] == "p":
            self._pop_to(len(self.stack) - 1)
        if tag in BLOCK_TAGS:
            self.flush()
        if tag not in BLOCK_TAGS and not self.skip and self.buf and self.buf[-1][-1:] in GLUE_AFTER:
            self.buf.append(" ")  # <span>"Quote."</span><span>by Author</span> must not read '."by'
        is_skip = tag in SKIP_TAGS
        role = a.get("role", "").lower()
        marks = (a.get("class", "") + " " + a.get("id", "")).lower()
        is_chrome = (tag in ("nav", "footer", "aside") or role in CHROME_ROLES
                     or (tag == "header" and not any(s[0] in CONTENT_TAGS for s in self.stack))
                     or "cookie" in marks or "consent" in marks)
        if tag == "footer" and any(s[0] == "article" for s in self.stack):
            is_chrome = False
        self.stack.append([tag, is_skip, is_chrome])
        self.skip += is_skip
        self.chrome += is_chrome
        if tag == "script":
            kind = a.get("type", "").lower()
            if "json" in kind or a.get("id") in ("__NEXT_DATA__", "__NUXT_DATA__"):
                self.capture = []
        elif tag == "title" and self.title is None and not self.skip:
            self.in_title = True
        elif self.skip:
            return
        elif tag == "pre":
            self.pre += 1
        elif tag in ("ul", "ol", "menu"):
            self.lists.append([tag == "ol", 1])
        elif tag == "li":
            self.li_pending.append(True)
        elif tag == "a":
            if self.buf and self.buf[-1][-1:].isalnum():
                self.buf.append(" ")  # <a>One</a><a>Two</a> must not read "OneTwo"
            href = self._link(a.get("href", ""))
            self.anchor = [len(self.buf), href] if self.want_links and href else None
        elif tag == "table":
            if self.tables:
                self.tables[-1]["nested"] = True
            self.table_seq += 1
            self.tables.append({"id": self.table_seq, "start": len(self.blocks), "rows": 0, "col": 0,
                                "cols": 0, "nested": False})
        elif tag == "tr" and self.tables:
            self.tables[-1]["rows"] += 1
            self.tables[-1]["col"] = 0
        elif tag in ("td", "th") and self.tables:
            t = self.tables[-1]
            t["rows"] = max(t["rows"], 1)
            t["col"] += 1
            t["cols"] = max(t["cols"], t["col"])

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self._pop_to(i)
                return

    def _pop_to(self, index: int) -> None:
        while len(self.stack) > index:
            tag = self.stack[-1][0]
            if tag in BLOCK_TAGS:
                self.flush()
            _, is_skip, is_chrome = self.stack.pop()
            self.skip -= is_skip
            self.chrome -= is_chrome
            if tag == "script":
                if self.capture is not None:
                    self.json_blobs.append("".join(self.capture))
                self.capture = None
            elif tag == "title":
                self.in_title = False
            elif self.skip:
                continue
            elif tag == "pre":
                self.pre = max(0, self.pre - 1)
            elif tag in ("ul", "ol", "menu") and self.lists:
                self.lists.pop()
            elif tag == "li" and self.li_pending:
                self.li_pending.pop()
            elif tag == "a":
                self._close_anchor()
                self.anchor = None
            elif tag == "table" and self.tables:
                self._close_table()

    def handle_data(self, data):
        if self.capture is not None:
            self.capture.append(data)
        elif self.in_title:
            self.title = ((self.title or "") + data)
        elif not self.skip:
            self.buf.append(data)

    # -- helpers
    def _link(self, href: str) -> str:
        url = clean_url(href, self.base)
        if url:
            self.links.append(url)
        return url

    def _close_anchor(self) -> None:
        if not self.anchor:
            return
        start, href = self.anchor
        text = WS.sub(" ", "".join(self.buf[start:]).replace(BR, " ")).strip()
        if text and not text.startswith("["):
            self.buf[start:] = [f"[{text}]({href})"]

    def flush(self) -> None:
        if self.anchor:
            self._close_anchor()
            self.anchor[0] = 0
        raw = "".join(self.buf)
        self.buf.clear()
        if not raw.strip(" \t\r\n" + BR):
            return
        kind, level = "p", 0
        for entry in reversed(self.stack):
            tag = entry[0]
            if tag in HEADINGS:
                kind, level = "h", HEADINGS[tag]
            elif tag == "li":
                kind = "li"
            elif tag == "pre":
                kind = "pre"
            elif tag == "blockquote":
                kind = "quote"
            elif tag == "dt":
                kind = "dt"
            elif tag in ("td", "th"):
                kind = "cell"
            elif tag == "table":
                pass
            else:
                continue
            break
        if kind == "pre":
            text = raw.replace(BR, "\n").strip("\n")
        else:
            text = WS.sub(" ", raw)
            text = re.sub(r" ?%s ?" % BR, "\n", text)
            text = re.sub(r"\n{2,}", "\n", text).strip()
        if not text or (len(text) < 40 and SKIP_LINK.fullmatch(text)):
            return
        block = Block(kind, text, chrome=self.chrome > 0, level=level)
        if kind == "li":
            block.level = max(1, len(self.lists))
            if self.lists:
                block.ordered = self.lists[-1][0]
            if self.li_pending and self.li_pending[-1]:
                self.li_pending[-1] = False
                block.first = True
                if self.lists and block.ordered:
                    block.col = self.lists[-1][1]
                    self.lists[-1][1] += 1
        elif kind == "cell" and self.tables:
            t = self.tables[-1]
            block.tbl, block.row, block.col = t["id"], t["rows"], t["col"]
        self.blocks.append(block)

    def _close_table(self) -> None:
        """A real data table becomes one pipe table; a layout table stays as paragraphs."""
        self.flush()
        t = self.tables.pop()
        blocks = self.blocks[t["start"]:]
        cells = {}
        ok = bool(blocks) and not t["nested"] and t["rows"] >= 2 and t["cols"] >= 2
        for b in blocks:
            if b.kind != "cell" or b.tbl != t["id"] or (b.row, b.col) in cells or len(b.text) > 300:
                ok = False
                break
            cells[(b.row, b.col)] = b.text.replace("\n", " ").replace("|", "\\|")
        if not ok:
            for b in blocks:
                if b.kind == "cell":
                    b.kind = "p"
            return
        rows = [[cells.get((r, c), "") for c in range(1, t["cols"] + 1)] for r in range(1, t["rows"] + 1)]
        rows = [r for r in rows if any(r)]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + " --- |" * t["cols"]]
        lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        chrome = all(b.chrome for b in blocks)
        self.blocks[t["start"]:] = [Block("table", "\n".join(lines), chrome=chrome)]

    def finish(self) -> "Extractor":
        try:
            self.close()
        except Exception:
            pass
        self._pop_to(0)
        self.flush()
        for b in self.blocks:
            if b.kind == "cell":
                b.kind = "p"
        self.title = WS.sub(" ", self.title or "").strip()
        return self


def render_blocks(blocks: list[Block]) -> str:
    out: list[str] = []
    prev = None
    root_ordered = None  # kind of the top-level list being written, to split a <ul> from a following <ol>
    for b in blocks:
        tight = prev == "li" and b.kind == "li"
        if b.kind == "h":
            text = "#" * b.level + " " + b.text.replace("\n", " ")
        elif b.kind == "li":
            pad = "  " * (b.level - 1)
            mark = (f"{b.col}. " if b.ordered else "- ") if b.first else "  "
            text = pad + mark + b.text.replace("\n", "\n" + pad + "  ")
            if b.level == 1:
                tight = tight and root_ordered == b.ordered
                root_ordered = b.ordered
        elif b.kind == "pre":
            text = "```\n" + b.text + "\n```"
        elif b.kind == "quote":
            text = "> " + b.text.replace("\n", "\n> ")
        elif b.kind == "dt":
            text = "**" + b.text + "**"
        else:
            text = b.text
        if b.kind != "li":
            root_ordered = None
        out.append(("\n" if tight else "\n\n") + text)
        prev = b.kind
    return "".join(out).strip()


def count_words(text: str) -> int:
    return len(WORD.findall(text))


def json_text_strings(blobs: list[str], limit: int = 400) -> list[str]:
    """Human-readable strings inside embedded JSON (Next.js / Nuxt page data)."""
    found, seen = [], set()

    def walk(node):
        if len(found) >= limit:
            return
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str):
            s = node.strip()
            if "<" in s and ">" in s:
                s = render_blocks(Extractor("http://x/").feed_all(s).blocks)
            s = WS.sub(" ", s).strip()
            letters = sum(ch.isalnum() or ch == " " for ch in s)
            if (len(s) >= 25 and s.count(" ") >= 3 and letters / len(s) > 0.85
                    and not s.startswith(("http", "/", "{", "[")) and s not in seen):
                seen.add(s)
                found.append(s)

    for blob in blobs:
        try:
            walk(json.loads(blob))
        except ValueError:
            continue
    return found


def _feed_all(self, text: str):
    try:
        self.feed(text)
    except Exception:
        pass
    return self.finish()


Extractor.feed_all = _feed_all


class Page:
    def __init__(self, url: str, html_text: str, links: bool = False, alt: bool = True, shell_words: int = 50):
        ex = Extractor(url, links=links, alt=alt).feed_all(html_text)
        self.url = url
        self.title = ex.title or ex.meta.get("og:title", "")
        self.description = ex.meta.get("description") or ex.meta.get("og:description", "")
        self.lang = ex.lang
        self.canonical = ex.canonical
        self.blocks = ex.blocks
        self.links = ex.links
        self.raw_words = count_words(" ".join(b.text for b in ex.blocks))
        self.source = "html"
        self.shell = self.raw_words < shell_words
        self.js_markers = bool(SHELL_MARKERS.search(html_text))
        if self.shell:
            extra = json_text_strings(ex.json_blobs)
            if count_words(" ".join(extra)) >= shell_words:
                self.blocks = self.blocks + [Block("h", "Embedded page data", level=2)] + \
                    [Block("p", s) for s in extra]
                self.source = "embedded-json"
        self.depth = 0
        self.rendered = False  # a renderer answered for this page, whether or not its text was better
        self.asked_renderer = False  # a shell page the crawl sent to the renderer
        self.step: dict | None = None  # the entry of result.json `steps` that saved it
        self.found_by = ""
        self.md = ""
        self.words = 0
        self.file = ""
        self.thin = False
        self.duplicate_of = ""


MD_IMAGE = re.compile(r"!\[([^\]\n]*)\]\([^)\s]*(?:\s+\"[^\"\n]*\")?\)")
MD_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*(?:\s+\"[^\"\n]*\")?\)")


def markdown_page(url: str, text: str, links: bool = False) -> Page:
    """A page that already arrived as markdown / plain text (llms-style or a reader service).
    Like an HTML page, it keeps link targets only with `links`: `[text](url)` becomes `text`."""
    page = Page(url, "")
    head = re.match(r"Title:[ \t]*(.*)\n\s*URL Source:.*\n(?:\s*(?:Published Time|Warning):.*\n)*\s*Markdown Content:\n", text)
    if head:  # the preamble r.jina.ai puts before the page
        page.title, text = head.group(1).strip(), text[head.end():]
    else:
        m = re.search(r"(?m)^#\s+(.+)$", text)
        page.title = m.group(1).strip() if m else ""
    page.links = [u for u in (clean_url(h) for h in re.findall(r"\]\((https?://[^)\s]+)\)", text)) if u]
    if not links:
        text = MD_LINK.sub(r"\1", MD_IMAGE.sub(r"\1", text))
        page.title = MD_LINK.sub(r"\1", page.title)
    page.blocks = [Block("p", part.strip()) for part in re.split(r"\n\s*\n", text) if part.strip()]
    page.raw_words = count_words(text)
    page.shell = False
    return page


def split_shared(pages: list[Page], min_pages: int = 4):
    """Find text repeated across pages (menus, footers) and remove it from each page.

    A block is shared when it is on at least 30% of pages (10% inside nav / header / footer),
    and at least 3. It is removed only where it sits in such a zone or next to another shared
    block (a heading: between two), so a repeated heading such as "Overview" stays in its page.
    Returns the shared blocks, in the order they first appear.
    """
    n = len(pages)
    shared_order: dict[str, Block] = {}
    if n < min_pages:
        for p in pages:
            for b in p.blocks:
                if b.chrome:
                    shared_order.setdefault(b.key, b)
            p.blocks = [b for b in p.blocks if not b.chrome]
        return list(shared_order.values())
    df: Counter = Counter()
    zone: Counter = Counter()
    for p in pages:
        for key in {b.key for b in p.blocks}:
            df[key] += 1
        for key in {b.key for b in p.blocks if b.chrome}:
            zone[key] += 1
    hi, lo = max(3, math.ceil(n * 0.30)), max(3, math.ceil(n * 0.10))
    shared = {k for k, c in df.items() if c >= hi or (c >= lo and zone[k] * 2 >= c)}
    for p in sorted(pages, key=lambda p: -sum(b.key in shared for b in p.blocks)):
        flags = [b.key in shared for b in p.blocks]
        keep = []
        for i, b in enumerate(p.blocks):
            before, after = i > 0 and flags[i - 1], i + 1 < len(flags) and flags[i + 1]
            near = (before and after) if b.kind == "h" else (before or after)
            if flags[i] and (b.chrome or near):
                shared_order.setdefault(b.key, b)
            else:
                keep.append(b)
        p.blocks = keep
    return list(shared_order.values())


# ── Rendering JavaScript pages ──────────────────────────────────────────────

def find_chrome() -> str | None:
    """A Chromium-family browser to run headless: $SCRAPE_SITE_CHROME, a known app path, or PATH."""
    override = os.environ.get("SCRAPE_SITE_CHROME")
    if override:
        return override
    for path in CHROME_PATHS:
        if os.access(path, os.X_OK):
            return path
    for name in CHROME_NAMES:
        if shutil.which(name):
            return shutil.which(name)
    return None


class Renderer:
    """Get the text of a page that needs a browser. mode: chrome | jina | cmd:<shell with {url}>."""

    def __init__(self, mode: str, fetcher, wait_ms: int = 8000):
        self.mode, self.fetcher, self.wait_ms = mode, fetcher, wait_ms
        self.lock = threading.Lock()
        self.failures = 0
        self.profile = None
        self.chrome = find_chrome() if mode == "chrome" else None
        if mode == "chrome" and not self.chrome:
            raise SystemExit("--render chrome: no Chrome, Chromium, Edge or Brave found; set SCRAPE_SITE_CHROME "
                             "to the browser binary, or use --render jina")

    def get(self, url: str):
        """('html' | 'markdown', text) or None. One page at a time."""
        with self.lock:
            if self.failures >= 3:
                return None
            try:
                got = self._get(url)
            except Exception as e:
                log(f"  render failed for {url}: {type(e).__name__}: {e}"[:300])
                got = None
            self.failures = 0 if got else self.failures + 1
            if self.failures == 3:
                log("  render: 3 failures in a row, no more rendering in this run "
                    "(inside the Claude Code sandbox, headless Chrome needs the sandbox off)")
            return got

    def _get(self, url: str):
        if self.mode == "jina":
            # X-Timeout: seconds Jina may wait for the page's JavaScript to settle. X-No-Cache: Jina's own cache
            # can hold a copy taken before the scripts ran (seen on quotes.toscrape.com/js/: 40 words, not 199).
            headers = {"X-Timeout": "20", "X-No-Cache": "true"}
            if os.environ.get("JINA_API_KEY"):
                headers["Authorization"] = "Bearer " + os.environ["JINA_API_KEY"]
            r = self.fetcher.get("https://r.jina.ai/" + url, accept="text/plain", headers=headers)
            return ("markdown", r.text()) if r.status == 200 and r.body.strip() else None
        if self.mode == "chrome":
            if not self.profile:  # a throwaway profile: never the user's own browser data
                self.profile = tempfile.mkdtemp(prefix="scrape-site-chrome-")
            cmd = [self.chrome, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                   "--mute-audio", f"--user-data-dir={self.profile}", f"--virtual-time-budget={self.wait_ms}",
                   *os.environ.get("SCRAPE_SITE_CHROME_ARGS", "").split(), "--dump-dom", url]
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if "<" not in out.stdout:
                raise RuntimeError((out.stderr.strip().splitlines() or ["headless browser printed nothing"])[-1])
            return "html", out.stdout
        if self.mode.startswith("cmd:"):
            cmd = self.mode[4:].replace("{url}", "'" + url.replace("'", "'\\''") + "'")
            out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=180)
            if out.returncode != 0 or not out.stdout.strip():
                raise RuntimeError(out.stderr.strip() or "render command printed nothing")
            is_html = "<html" in out.stdout[:2000].lower() or "<body" in out.stdout.lower()
            return ("html" if is_html else "markdown"), out.stdout
        raise ValueError(f"unknown --render mode: {self.mode}")

    def close(self) -> None:
        if self.profile:
            shutil.rmtree(self.profile, ignore_errors=True)


# ── Crawl ───────────────────────────────────────────────────────────────────

def ua_name(ua: str) -> str:
    return {UA_DEFAULT: "default", UA_BROWSER: "browser"}.get(ua, "custom")


class Crawl:
    def __init__(self, start: str, opts, fetcher=None):
        self.start = clean_url(start if "://" in start else "https://" + start)
        if not self.start:
            raise SystemExit(f"not an http(s) URL: {start}")
        self.o = opts
        self.fetcher = fetcher or Fetcher(ua=opts.user_agent, timeout=opts.timeout, delay=opts.delay)
        self.scope = Scope(self.start, prefix=opts.prefix, include=opts.include, exclude=opts.exclude,
                           subdomains=opts.subdomains)
        self.out = os.path.join(opts.out, bare_host(self.start).replace(":", "_"))
        self.cache = RawCache(None if opts.no_cache else os.path.join(self.out, "raw"), opts.refresh)
        self.renderer = Renderer(opts.render, self.fetcher) if opts.render else None
        self.robots = None
        self.heap: list = []
        self.seq = 0
        self.seen: set[str] = set()
        self.found_by: Counter = Counter()
        self.pages: list[Page] = []
        self.errors: list[dict] = []
        self.skipped: list[dict] = []
        self.documents: dict[str, dict] = {}
        self.llms: dict[str, str] = {}
        self.discovery: dict = {}
        self.stopped = ""
        self.fetched = 0
        self.retry: list = []
        self.too_deep: set[str] = set()
        self.cache_hits = 0
        self.final_keys: set[str] = set()
        self.shared_count = 0
        self.stage = 0  # 0 for the crawl, one more for each later round of second tries
        self.history: dict[str, list[dict]] = {}  # url key -> the failures it has had, oldest first
        self.failed_items: dict[str, tuple] = {}  # url -> queue item, for the pages in `errors`
        self.steps: list[dict] = []
        self.step: dict | None = None
        self.scope_report: dict | None = None  # `auto` says how it chose; `crawl` has nothing to choose
        self.robots_blocked_start = False
        self.under_prefix = 0
        self.content_sha256 = ""
        self.run_stats: dict = {}
        self.t0 = time.monotonic()

    # -- queue
    def push(self, url: str, depth: int, source: str, check_robots: bool = True) -> None:
        url = clean_url(url)
        if not url:
            return
        key = url_key(url)
        if key in self.seen:
            return
        ext = url_ext(url)
        if ext in ASSET_EXT:
            return
        if ext in DOC_EXT:
            return  # documents are recorded by note_document, from the page that links them
        if not self.scope.allows(url):
            return
        self.seen.add(key)
        if check_robots and self.robots and not self.o.ignore_robots \
                and not self.robots.can_fetch(ROBOTS_NAME, url):
            self.skipped.append({"url": url, "reason": "robots.txt"})
            return
        if not self.scope.take_variant(url):
            self.skipped.append({"url": url, "reason": "too many query-string variants"})
            return
        self.found_by[source] += 1
        self.under_prefix += not self.o.prefix or urllib.parse.urlsplit(url).path.startswith(self.o.prefix)
        self.seq += 1
        heapq.heappush(self.heap, (self.scope.rank(url), depth, self.seq, url, source))

    def note_document(self, url: str, linked_from: str) -> None:
        if url_ext(url) in DOC_EXT and url not in self.documents:
            self.documents[url] = {"url": url, "from": linked_from, "type": url_ext(url)[1:]}

    # -- discovery
    def discover(self) -> None:
        origin = origin_of(self.start)
        o = self.o
        fetcher = DiscoveryCache(self.fetcher, self.cache)
        sitemaps: list[str] = []
        if not o.ignore_robots or not o.no_sitemap:
            self.robots, sitemaps, delay = load_robots(fetcher, origin)
            if delay and not o.ignore_robots:
                self.fetcher.delay = max(self.fetcher.delay, min(float(delay), 5.0))
        self.robots_blocked_start = bool(self.robots and not o.ignore_robots
                                         and not self.robots.can_fetch(ROBOTS_NAME, self.start))
        self.push(self.start, 0, "start", check_robots=False)
        if o.page_only:
            return
        for u in o.extra_urls:
            self.push(u, 1, "urls-file")
        if not o.no_sitemap:
            if not sitemaps:
                sitemaps = [origin + p for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml",
                                                 "/sitemap-index.xml")]
            failed: list[str] = []
            urls, read, unread = read_sitemaps(fetcher, sitemaps, max_files=o.max_sitemaps, failed=failed)
            self.discovery["sitemap_files"] = read
            self.discovery["sitemap_files_unread"] = unread
            if failed:
                self.discovery["sitemap_files_failed"] = sorted(failed)
            self.discovery["sitemap_urls"] = len(urls)
            for u in urls:
                self.push(u, 1, "sitemap")
            wp, counts = wordpress_urls(fetcher, origin)
            if wp:
                self.discovery["wordpress_api"] = counts
            for u in wp:
                self.push(u, 1, "wordpress-api")
            self.llms = load_llms(fetcher, origin)
            for text in self.llms.values():
                for u in re.findall(r"https?://[^\s)>\]\"']+", text):
                    self.note_document(clean_url(u), origin + "/llms.txt")
                    self.push(u, 1, "llms.txt")

    # -- one URL
    def may_recover(self, url: str) -> bool:
        """The start URL is fetched even when robots.txt disallows it; no recovery touches it again."""
        return not (self.robots_blocked_start and url_key(url) == url_key(self.start))

    def tries_again(self, status: int) -> bool:
        """Whether a failure with this status, met now, would get another try in this run."""
        auto = self.o.cmd == "auto"
        if status in RETRYABLE and (self.stage == 0 or auto):
            return True
        return auto and status in REFUSED_STATUS and self.fetcher.ua == UA_DEFAULT

    def failure(self, item, key: str, error: dict) -> dict:
        self.history.setdefault(key, []).append(dict(error, stage=self.stage))
        return {"error": error, "item": item}

    def parse(self, url: str, kind: str, text: str) -> Page:
        if kind == "markdown":
            return markdown_page(url, text, links=self.o.links)
        return Page(url, text, links=self.o.links, alt=not self.o.no_alt, shell_words=self.o.shell_words)

    def render(self, url: str) -> Page | None:
        """The page as the renderer sees it (kept in raw/), or None when it gave nothing."""
        rkey = url_key(url) + "#render:" + self.o.render.split(":")[0]
        got = self.cache.get(rkey)
        got = (got[0]["kind"], got[1]) if got else self.renderer.get(url)
        if not got or (got[0] == "markdown" and JINA_ERROR.search(got[1][:1000])):
            return None
        self.cache.put(rkey, {"kind": got[0]}, got[1])
        return self.parse(url, got[0], got[1])

    def adopt(self, rendered: Page, page: Page) -> Page:
        """`rendered`, to take the place of `page`: what only the HTML had comes along."""
        rendered.title = rendered.title or page.title
        rendered.description = rendered.description or page.description
        rendered.links = rendered.links + page.links
        rendered.source = "rendered:" + self.o.render.split(":")[0]
        rendered.rendered = True
        rendered.asked_renderer = page.asked_renderer
        rendered.depth, rendered.found_by = page.depth, page.found_by
        return rendered

    def fetch_one(self, item, slow: bool = False):
        """Fetch one queued URL, or read it from raw/. `slow` is a second try, which waits out a timeout."""
        _, depth, _, url, source = item
        key = url_key(url)
        cached = self.cache.get(key)
        if cached:
            meta, text = cached
            failed = meta.get("failed", [])
            done = len(self.history.get(key, []))
            if done < len(failed) and self.stage <= failed[done]["stage"] and self.tries_again(failed[done]["status"]):
                # The run that cached this page saw it fail first. Fail it the same way again, so links are
                # queued in the same order and this run writes the same files.
                error = {k: v for k, v in failed[done].items() if k != "stage"}
                return self.failure(item, key, dict(error, url=url))
            self.cache_hits += 1
        else:
            r = self.fetcher.get(url, quick=not slow)
            if r.status != 200:
                error = {"url": url, "status": r.status, "error": r.error or f"HTTP {r.status}"}
                if r.cut:
                    error["cut"] = True
                return self.failure(item, key, error)
            final = clean_url(r.final) or url
            if not self.scope.same_site(final):
                return {"skip": {"url": url, "reason": f"redirects off-site to {final}"}}
            kind = "html" if r.ctype in ("text/html", "application/xhtml+xml", "") else \
                "markdown" if r.ctype in ("text/markdown", "text/plain") else ""
            if not kind:
                return {"skip": {"url": url, "reason": f"not HTML ({r.ctype})"}, "doc": url}
            meta, text = {"url": url, "final": final, "kind": kind}, r.text()
            if self.history.get(key):
                meta["failed"] = self.history[key]
            self.cache.put(key, meta, text)
        page = self.parse(meta["final"], meta["kind"], text)
        page.depth, page.found_by = depth, source
        if self.renderer and (self.o.render_all or (page.shell and page.source == "html")) \
                and (self.o.cmd != "auto" or self.may_recover(url)):
            page.asked_renderer = True
            rendered = self.render(meta["final"])
            if rendered:
                if rendered.raw_words > page.raw_words:
                    page = self.adopt(rendered, page)
                page.rendered = True
        return {"page": page, "requested": url}

    def fail(self, item, error: dict) -> None:
        self.errors.append(error)
        self.failed_items[error["url"]] = item

    def take(self, res: dict, final: bool = False) -> None:
        """Record one fetch result and queue the links it found."""
        if "error" in res:
            if final or res["error"]["status"] not in RETRYABLE:
                self.fail(res["item"], res["error"])
            else:
                self.retry.append(res)
        if "skip" in res:
            self.skipped.append(res["skip"])
        if "doc" in res:
            self.documents.setdefault(res["doc"], {"url": res["doc"], "from": "", "type": "other"})
        page = res.get("page")
        if not page:
            return
        fkey = url_key(page.url)
        if fkey in self.final_keys:
            self.skipped.append({"url": res["requested"], "reason": f"redirects to {page.url}"})
            return
        self.final_keys.add(fkey)
        self.seen.add(fkey)
        page.step = self.step
        self.pages.append(page)
        self.follow(page)

    def follow(self, page: Page) -> None:
        o = self.o
        for link in page.links:
            self.note_document(link, page.url)
            if o.page_only or o.no_follow:
                continue
            if page.depth < o.max_depth:
                self.push(link, page.depth + 1, "links")
            elif (url_key(link) not in self.seen and url_ext(link) not in ASSET_EXT | DOC_EXT
                  and self.scope.allows(link)):
                self.too_deep.add(link)  # never dropped silently: the summary reports these

    def out_of_time(self) -> bool:
        if not self.stopped and time.monotonic() - self.t0 > self.o.time_limit:
            self.stopped = f"time limit ({self.o.time_limit}s) reached"
        return bool(self.stopped)

    def drain(self, pool) -> None:
        o = self.o
        while self.heap and self.fetched < o.max_pages and not self.out_of_time():
            batch = [heapq.heappop(self.heap)
                     for _ in range(min(len(self.heap), o.workers * 3, o.max_pages - self.fetched))]
            self.fetched += len(batch)
            for res in pool.map(self.fetch_one, batch):
                self.take(res)
            if self.fetched % 60 < len(batch):
                log(f"  {bare_host(self.start)}: {len(self.pages)} pages, {len(self.heap)} queued")

    def begin(self, name: str, **info) -> dict:
        """Start an entry of `steps`. Pages saved from here on count for it."""
        self.step = dict(step=name, **info)
        self.steps.append(self.step)
        return self.step

    def refetch(self, failed: list[tuple]) -> None:
        """One slow, serial try for each (queue item, error); a page that fails again is an error."""
        self.stage += 1
        self.fetcher.delay = max(self.fetcher.delay, 1.0)
        for item, error in failed:
            if self.out_of_time():
                self.fail(item, dict(error, error=error["error"] + "; then out of time"))
            else:
                self.take(self.fetch_one(item, slow=True), final=True)

    def crawl_queue(self, pool) -> None:
        """Fetch the queue, give what failed one slow second try, and fetch what that found."""
        self.drain(pool)
        if self.retry and not self.stopped:
            # Pages that failed with a network error or 429 / 5xx get one slow, serial second try.
            failed, self.retry = self.retry, []
            log(f"  {bare_host(self.start)}: retrying {len(failed)} failed pages slowly")
            self.refetch([(res["item"], res["error"]) for res in failed])
            self.drain(pool)
        for res in self.retry:  # no second try left for these; they keep their status
            self.fail(res["item"], dict(res["error"], error=res["error"]["error"] + "; not retried"))
        self.retry = []

    def run(self) -> "Crawl":
        self.t0 = time.monotonic()
        self.begin("crawl", user_agent=ua_name(self.o.user_agent))
        self.discover()
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.o.workers) as pool:
                self.crawl_queue(pool)
        finally:
            self.close()
        return self.wrap_up()

    def close(self) -> None:
        if self.renderer:
            self.renderer.close()

    def wrap_up(self) -> "Crawl":
        if self.heap and not self.stopped:
            self.stopped = f"--max-pages {self.o.max_pages} reached"
        self.finish()
        return self

    def narrow(self, prefix: str) -> None:
        """Fix the prefix after discovery: forget what was queued outside it, as if the crawl had had it all along."""
        self.scope.prefix = prefix
        dropped = [item for item in self.heap if not self.scope.allows(item[3])]
        self.heap = [item for item in self.heap if self.scope.allows(item[3])]
        heapq.heapify(self.heap)
        self.found_by -= Counter(item[4] for item in dropped)
        self.seen.difference_update(url_key(item[3]) for item in dropped)
        self.skipped = [s for s in self.skipped if self.scope.allows(s["url"])]
        self.too_deep = {u for u in self.too_deep if self.scope.allows(u)}

    # -- output
    def finish(self) -> None:
        o = self.o
        # Start page first, then by path; a URL without a query string wins over its ?variants.
        self.pages.sort(key=lambda p: (p.depth > 0, urllib.parse.urlsplit(p.url).path,
                                       bool(urllib.parse.urlsplit(p.url).query), len(p.url), p.url))
        self.errors.sort(key=lambda e: e["url"])
        self.skipped.sort(key=lambda s: (s["url"], s["reason"]))
        shared = [] if o.keep_shared else split_shared(self.pages)
        self.shared_count = len(shared)
        hashes: dict[str, str] = {}
        used: set[str] = set()
        for p in self.pages:
            p.md = render_blocks(p.blocks)
            p.words = count_words(p.md)
            p.thin = p.words < o.thin_words
            digest = hashlib.sha1(p.md.encode()).hexdigest()
            if p.words and digest in hashes:
                p.duplicate_of = hashes[digest]
                continue
            hashes[digest] = p.url
            name = page_file(p.url)
            while name.lower() in used:
                name = name[:-3] + "_.md"
            used.add(name.lower())
            p.file = "pages/" + name
        pages_dir = os.path.join(self.out, "pages")
        if os.path.isdir(pages_dir):
            shutil.rmtree(pages_dir)
        os.makedirs(pages_dir, exist_ok=True)
        site = []
        for p in self.pages:
            if not p.file:
                continue
            path = os.path.join(self.out, p.file)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            front = ["---", f"url: {p.url}", f"title: {json.dumps(p.title, ensure_ascii=False)}"]
            if p.description:
                front.append(f"description: {json.dumps(p.description, ensure_ascii=False)}")
            if p.lang:
                front.append(f"lang: {p.lang}")
            front += [f"words: {p.words}", "---", ""]
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(front) + p.md + "\n")
            site.append(f"===== {p.url} | {p.title} =====\n\n{p.md}\n")
        with open(os.path.join(self.out, "site.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(site))
        with open(os.path.join(self.out, "shared.md"), "w", encoding="utf-8") as f:
            f.write("<!-- Text repeated across pages (menus, headers, footers). Removed from the "
                    "page files and kept here once. -->\n\n" + render_blocks(shared) + "\n")
        for name, text in self.llms.items():
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
                f.write(text)
        if o.docs:
            self.download_documents()
        self.content_sha256 = self.hash_content()
        # Everything that may differ between two runs over the same responses, and nothing else.
        self.run_stats = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                          "seconds": round(time.monotonic() - self.t0),
                          "requests": getattr(self.fetcher, "requests", 0),
                          "retried": getattr(self.fetcher, "retried", 0),
                          "cut_responses": getattr(self.fetcher, "cut", 0),
                          "from_cache": self.cache_hits}
        for name, data in (("manifest.json", self.manifest()), ("result.json", self.result())):
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)

    def hash_content(self) -> str:
        """SHA-256 over every saved page file (path and bytes, in path order), then shared.md."""
        digest = hashlib.sha256()
        for name in sorted(p.file for p in self.pages if p.file) + ["shared.md"]:
            with open(os.path.join(self.out, name), "rb") as f:
                data = f.read()
            digest.update(f"{name}\0{len(data)}\0".encode() + data)
        return digest.hexdigest()

    def download_documents(self) -> None:
        folder = os.path.join(self.out, "docs")
        os.makedirs(folder, exist_ok=True)
        pdftotext = shutil.which("pdftotext")
        for doc in list(self.documents.values())[: self.o.max_docs]:
            name = re.sub(r"[^\w.\-]+", "-", urllib.parse.unquote(urllib.parse.urlsplit(doc["url"]).path
                                                                  .rsplit("/", 1)[-1]))[:120] or "document"
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                r = self.fetcher.get(doc["url"], accept="*/*", max_bytes=60_000_000)
                if r.status != 200:
                    doc["error"] = r.error or f"HTTP {r.status}"
                    continue
                with open(path, "wb") as f:
                    f.write(r.body)
            doc["file"] = "docs/" + name
            if name.lower().endswith(".pdf") and pdftotext:
                txt = path[:-4] + ".txt"
                if os.path.exists(txt) or subprocess.run([pdftotext, "-layout", path, txt],
                                                         capture_output=True).returncode == 0:
                    doc["text"] = "docs/" + os.path.basename(txt)

    def manifest(self) -> dict:
        saved = [p for p in self.pages if p.file]
        left = sorted(item[3] for item in self.heap)
        too_deep = sorted(u for u in self.too_deep if url_key(u) not in self.seen)
        return {
            "start": self.start, "host": bare_host(self.start), "out": self.out,
            "scope": {"prefix": self.scope.prefix, "include": self.o.include, "exclude": self.o.exclude,
                      "max_pages": self.o.max_pages},
            "counts": {"saved": len(saved), "words": sum(p.words for p in saved),
                       "duplicates": sum(1 for p in self.pages if p.duplicate_of),
                       "errors": len(self.errors), "skipped": len(self.skipped),
                       "not_fetched": len(left), "beyond_max_depth": len(too_deep),
                       "documents": len(self.documents),
                       "shell": sum(1 for p in saved if p.shell and p.source == "html"),
                       "thin": sum(1 for p in saved if p.thin), "shared_blocks": self.shared_count},
            "discovery": dict(self.discovery, found_by=dict(self.found_by), llms=sorted(self.llms)),
            "stopped": self.stopped,
            "pages": [{"url": p.url, "file": p.file, "title": p.title, "words": p.words, "depth": p.depth,
                       "found_by": p.found_by, "source": p.source, "shell": p.shell and p.source == "html",
                       "js_markers": p.js_markers, "thin": p.thin, "duplicate_of": p.duplicate_of}
                      for p in self.pages],
            "errors": self.errors, "skipped": self.skipped, "not_fetched": left[:5000],
            "beyond_max_depth": too_deep[:5000],
            "documents": [self.documents[url] for url in sorted(self.documents)],
            "run": self.run_stats,
        }

    # -- the result a program acts on
    def command(self, **changes) -> str:
        """This crawl of this site again, as a command to run, with some options changed. Never --refresh:
        the next run should keep what this one fetched."""
        argv = option_argv(self.o, self.start, refresh=False, **changes)
        return shlex.join(["python3", SCRIPT_PATH, *argv])

    def next_steps(self, counts: dict) -> list[dict]:
        """One entry for each thing that kept the crawl short, always in this order."""
        o = self.o
        found: list[dict] = []

        def add(reason: str, needs: str, say: str, command: str | None = None) -> None:
            found.append({"reason": reason, "needs": needs, "say": say, "command": command})

        def codes(rows: list[dict]) -> str:
            return ", ".join(f"{status}: {n}" for status, n in sorted(Counter(e["status"] for e in rows).items()))

        failed_docs = [d for d in self.documents.values() if d.get("error")]
        proxied = [x["url"] for x in self.errors + failed_docs if proxy_refused(x.get("error"))]
        errors = [e for e in self.errors if not proxy_refused(e.get("error"))]
        network = [e for e in errors if not e["status"]]
        refused = [e for e in errors if e["status"] in REFUSED_STATUS]
        broken = [e for e in errors if e["status"] and e["status"] not in REFUSED_STATUS]
        unrendered = [p for p in self.pages if p.file and p.shell and p.source == "html" and not p.rendered]

        if proxied:
            hosts = " and ".join(sorted({h for url in proxied for h in (bare_host(url), "www." + bare_host(url))}))
            add("proxy_refused", "allowed_domains",
                f"The network sandbox's proxy refused the connection, not the site. In Claude Code, add {hosts} "
                f"to the Bash call's allowed_domains.", self.command())
        if self.robots_blocked_start:
            add("robots_blocked_start", "user_permission",
                "robots.txt disallows the start URL. Ignore it only with the site owner's consent.",
                self.command(ignore_robots=True))
        if refused:
            add("refused", "user_decision",
                f"{len(refused)} page(s) are still refused (HTTP {codes(refused)}). "
                + ("--browser-ua may get them. " if o.cmd == "crawl" and o.user_agent == UA_DEFAULT else "")
                + "Firecrawl may get them: see the Fallbacks table in the scrape-site skill.")
        if network:
            cut = sum(1 for e in network if e.get("cut")) * 2 > len(network)
            add("errors_network", "sandbox_off" if cut else "rerun",
                f"{len(network)} page(s) failed with a network error. "
                + ("Most were cut off mid-response: run again with the sandbox off." if cut else
                   "Run again: the cache keeps what worked."), self.command())
        if broken:
            add("errors_http", "none",
                f"{len(broken)} page(s) returned an HTTP error ({codes(broken)}). These are the site's own broken links.")
        if unrendered:
            browser = find_chrome()
            add("shell_pages", "sandbox_off" if browser else "install_browser",
                f"{len(unrendered)} page(s) hold almost no text without JavaScript. "
                + ("A browser is installed; headless Chrome needs the sandbox off." if browser else
                   "No Chrome, Chromium, Edge or Brave was found: install one or set SCRAPE_SITE_CHROME.")
                + (" --hosted-ok would let Jina Reader render them instead; it sends Jina the page URLs."
                   if o.cmd == "auto" and not o.hosted_ok else ""),
                self.command(**({} if o.render else {"render": "chrome"})))
        if counts["not_fetched"] and self.stopped.startswith("--max-pages"):
            cap = math.ceil((self.fetched + counts["not_fetched"]) / 100) * 100
            add("not_fetched_cap", "user_decision",
                f"{counts['not_fetched']} more pages exist than the {o.max_pages}-page cap.",
                self.command(max_pages=cap))
        if self.stopped.startswith("time limit"):
            add("not_fetched_time", "rerun",
                f"The {o.time_limit}s time limit stopped the crawl. Run again: the cache keeps what worked.",
                self.command())
        if counts["beyond_max_depth"]:
            add("beyond_max_depth", "rerun",
                f"{counts['beyond_max_depth']} page(s) are more than {o.max_depth} links from the start.",
                self.command(max_depth=max(1, o.max_depth * 2)))
        if failed_docs:
            add("docs_failed", "rerun", f"{len(failed_docs)} document download(s) failed.", self.command())
        return found

    def step_report(self) -> list[dict]:
        """`steps`, with `saved` counted: the page files whose text each step got."""
        report = []
        for step in self.steps:
            if step["step"] == "render_shell":  # part of the crawl itself; left out when nothing needed it
                asked = [p for p in self.pages if p.asked_renderer]
                if asked:
                    report.append(dict(step, tried=len(asked), saved=sum(
                        1 for p in asked if p.file and p.source.startswith("rendered:"))))
            elif "saved" in step:
                report.append(dict(step))
            else:
                report.append(dict(step, saved=sum(1 for p in self.pages if p.file and p.step is step)))
        return report

    def result(self) -> dict:
        """The contents of result.json."""
        o = self.o
        counts = self.manifest()["counts"]
        steps = self.next_steps(counts)
        reasons = [step["reason"] for step in steps]
        if not counts["saved"]:
            status = "blocked" if REFUSALS.intersection(reasons) else "failed"
        else:  # the site's own broken links do not make a crawl partial
            status = "partial" if set(reasons) - {"errors_http"} else "complete"
        keys = ("saved", "words", "duplicates", "errors", "shell", "thin", "not_fetched", "beyond_max_depth",
                "documents")
        return {
            "start": self.start, "out": self.out, "status": status, "reasons": reasons, "next": steps,
            "scope": self.scope_report or {"rule": "explicit" if o.prefix else "whole_host", "prefix": o.prefix,
                                           "known_urls": self.seq, "under_prefix": self.under_prefix},
            "steps": self.step_report(),
            "counts": {key: counts[key] for key in keys},
            "content_sha256": self.content_sha256,
            "run": self.run_stats,
        }

    def summary(self) -> str:
        m = self.manifest()
        c, run = m["counts"], m["run"]
        saved = [p for p in self.pages if p.file]
        lines = [f"== {m['host']} ==", f"out: {self.out}",
                 f"pages saved: {c['saved']}  words: {c['words']:,}  (~{int(c['words'] * 1.4):,} tokens)  "
                 f"requests: {run['requests']}" + (f" (+{run['from_cache']} pages from cache)" if run["from_cache"] else "") + (f" ({run['retried']} retries, {run['cut_responses']} cut-off "
                                                    f"responses; recovered unless listed under ERRORS)" if run["retried"] else "") + f"  time: {run['seconds']}s",
                 "found by: " + (", ".join(f"{k} {v}" for k, v in self.found_by.most_common()) or "-")]
        if self.scope_report:
            s = self.scope_report
            lines.insert(2, f"scope: {s['rule']}, {s['prefix'] or 'whole host'} "
                            f"({s['under_prefix']:,} of {s['known_urls']:,} known URLs)")
        sections = Counter("/" + (urllib.parse.urlsplit(p.url).path.strip("/").split("/")[0]) for p in saved)
        lines.append("sections: " + ", ".join(f"{k} ({v})" for k, v in sections.most_common(10)))
        langs = Counter(p.lang.split("-")[0].lower() for p in saved if p.lang)
        if len(langs) > 1:
            lines.append("languages: " + ", ".join(f"{k} {v}" for k, v in langs.most_common(6)))
        if self.llms:
            lines.append("site publishes: " + ", ".join(f"{k} ({len(v):,} chars, saved)" for k, v in self.llms.items()))
        other = Counter(p.source for p in saved if p.source != "html")
        if other:
            lines.append("text source other than plain HTML: " + ", ".join(f"{k} {v}" for k, v in other.items()))

        def sample(urls, n=6):
            paths = [urllib.parse.urlsplit(u).path or "/" for u in urls[:n]]
            return ", ".join(paths) + (f", +{len(urls) - n} more" if len(urls) > n else "")

        shell = [p.url for p in saved if p.shell and p.source == "html" and not p.rendered]
        if shell:
            lines.append(f"SHELL pages (almost no text in the HTML, probably JavaScript): {len(shell)} -> "
                         f"{sample(shell)}  | "
                         + ("see `next` in result.json" if self.o.cmd == "auto" else
                            "re-run with --render chrome (or jina)"))
        short = [p.url for p in saved if p.shell and p.source == "html" and p.rendered]
        if short:  # the same `unrendered` rule as result.json, so the two never disagree
            lines.append(f"short pages, rendered and still short (nothing to do): {len(short)} -> {sample(short)}")
        thin = [p.url for p in saved if p.thin and not (p.shell and p.source == "html")]
        if thin:
            lines.append(f"thin pages (<{self.o.thin_words} words once shared text is removed): {len(thin)} -> {sample(thin)}")
        if c["duplicates"]:
            lines.append(f"duplicates dropped (same text as another page): {c['duplicates']}")
        if self.errors:
            codes = Counter(str(e["status"] or "network") for e in self.errors)
            lines.append(f"ERRORS: {len(self.errors)} ({', '.join(f'{k}: {v}' for k, v in codes.items())}) -> "
                         f"{sample([e['url'] for e in self.errors])}")
        robots = [s["url"] for s in self.skipped if s["reason"] == "robots.txt"]
        if robots:
            lines.append(f"blocked by robots.txt: {len(robots)} -> {sample(robots)}")
        if c["not_fetched"]:
            rest = Counter("/" + urllib.parse.urlsplit(u).path.strip("/").split("/")[0] for u in m["not_fetched"])
            lines.append(f"NOT FETCHED: {c['not_fetched']} URLs ({self.stopped}); biggest sections: "
                         + ", ".join(f"{k} ({v})" for k, v in rest.most_common(6))
                         + " | raise --max-pages or narrow with --prefix; a re-run reuses the cache")
        elif self.stopped:
            lines.append(f"STOPPED: {self.stopped}")
        if c["beyond_max_depth"]:
            lines.append(f"NOT FETCHED: {c['beyond_max_depth']} URLs are more than --max-depth {self.o.max_depth} links "
                         f"from the start -> {sample(m['beyond_max_depth'])} | re-run with a higher --max-depth")
        if any(proxy_refused(e.get("error")) for e in self.errors):
            lines.append(PROXY_HINT)
        if self.discovery.get("sitemap_files_unread"):
            lines.append(f"sitemap files not read: {self.discovery['sitemap_files_unread']} (raise --max-sitemaps)")
        if self.discovery.get("sitemap_files_failed"):
            lines.append(f"sitemap files that failed twice: {len(self.discovery['sitemap_files_failed'])} -> "
                         f"{sample(self.discovery['sitemap_files_failed'])} (run again)")
        if self.documents:
            kinds = Counter(d["type"] for d in self.documents.values())
            done = sum(1 for d in self.documents.values() if d.get("file"))
            failed = sum(1 for d in self.documents.values() if d.get("error"))
            lines.append(f"documents linked: {len(self.documents)} ({', '.join(f'{k} {v}' for k, v in kinds.most_common(6))})"
                         + (f"; {done} downloaded to docs/" + (f", {failed} failed (see manifest.json)" if failed else "")
                            if done or failed else "; --docs downloads them (PDF text via pdftotext)"))
        lines.append(f"shared text (menus, footers) moved to shared.md: {c['shared_blocks']} blocks")
        lines.append("read: site.md (all pages; grep -n '^===== ' lists them), pages/*.md, manifest.json")
        return "\n".join(lines)


# ── auto: scope rule, crawl, recoveries ─────────────────────────────────────

def pick_render_mode(hosted_ok: bool) -> str | None:
    """What `auto` renders with: the local browser if it passes a self-test, else Jina if the user allowed it."""
    if find_chrome():
        browser = Renderer("chrome", None)
        try:
            got = browser._get("data:text/html,<p>ok</p>")
        except Exception:  # its error text is long and reads like a crash; result.json carries what to do
            got = None
        finally:
            browser.close()
        if got and "<p>ok</p>" in got[1]:
            return "chrome"
        log("headless Chrome did not start (inside a sandbox it needs the sandbox off): crawling without "
            "rendering" + (", Jina Reader renders instead" if hosted_ok else "; result.json says what to do"))
    return "jina" if hosted_ok else None


def auto(start: str, opts, render_mode: str | None, fetcher=None) -> Crawl:
    """One site, start to finish: discover, fix the scope, crawl, then recoveries A, B and C."""
    o = argparse.Namespace(**dict(vars(opts), render=render_mode))
    crawl = Crawl(start, o, fetcher=fetcher)
    try:
        first = first_look(crawl)
        if first and first.get("error", {}).get("status") in REFUSED_STATUS and crawl.fetcher.ua == UA_DEFAULT \
                and crawl.may_recover(crawl.start):
            crawl = restart_as_browser(crawl)
            first = first_look(crawl)
            crawl.steps[0]["saved"] = int(bool(first and first.get("page")))
        else:
            crawl.begin("crawl", user_agent=ua_name(o.user_agent))
        if crawl.renderer:  # pages it renders still count for the crawl, so this step is not the current one
            crawl.steps.append({"step": "render_shell", "renderer": render_mode})
        if first:
            crawl.take(first)
        apply_scope(crawl, first)
        with concurrent.futures.ThreadPoolExecutor(max_workers=o.workers) as pool:
            crawl.crawl_queue(pool)
            recover_refused(crawl, pool)
            recover_failed(crawl, pool)
            recover_javascript(crawl, pool)
    finally:
        crawl.close()
    return crawl.wrap_up()


def first_look(crawl: Crawl) -> dict | None:
    """Discovery, then the start page, whose links the scope rule counts. Returns the fetch result, not yet taken."""
    crawl.discover()
    if not crawl.heap or crawl.fetched >= crawl.o.max_pages:
        return None
    crawl.fetched += 1
    return crawl.fetch_one(heapq.heappop(crawl.heap))


def restart_as_browser(refused: Crawl) -> Crawl:
    """Recovery A for a refused start page: start over, with the browser User-Agent and the same rate limit."""
    refused.close()
    refused.fetcher.ua = UA_BROWSER
    crawl = Crawl(refused.start, refused.o, fetcher=refused.fetcher)
    crawl.t0, crawl.history = refused.t0, refused.history
    crawl.begin("restart_browser_ua", tried=1, saved=0)
    crawl.begin("crawl", user_agent="browser")
    return crawl


def apply_scope(crawl: Crawl, first: dict | None) -> None:
    known = [crawl.start] + [item[3] for item in crawl.heap] + sorted(crawl.too_deep)
    start = crawl.start
    page = (first or {}).get("page")
    if page and not is_root_like(urllib.parse.urlsplit(start).path):
        # A start page that moved elsewhere (a locale redirect) means "that section", not an empty one.
        if not urllib.parse.urlsplit(page.url).path.startswith(urllib.parse.urlsplit(start).path):
            start = page.url
    rule, prefix = choose_scope(start, known, crawl.o.max_pages, crawl.o.prefix)
    if prefix and rule != "explicit":
        crawl.narrow(prefix)
        if page in crawl.pages:  # a link may have been passed over as "seen" because of a URL just dropped
            crawl.follow(page)
    crawl.scope_report = {"rule": rule, "prefix": prefix, "known_urls": len(known), "under_prefix": sum(
        1 for u in known if not prefix or urllib.parse.urlsplit(u).path.startswith(prefix))}


def again(crawl: Crawl, pool, name: str, wanted, **info) -> int:
    """Try the errors `wanted` picks once more and crawl what they lead to. Returns how many were tried."""
    picked = sorted((e for e in crawl.errors if wanted(e) and crawl.may_recover(e["url"])), key=lambda e: e["url"])
    if not picked or crawl.out_of_time():
        return 0
    crawl.begin(name, **info, tried=len(picked))
    urls = {e["url"] for e in picked}
    crawl.errors = [e for e in crawl.errors if e["url"] not in urls]
    crawl.refetch([(crawl.failed_items[e["url"]], e) for e in picked])
    crawl.crawl_queue(pool)
    return len(picked)


def recover_refused(crawl: Crawl, pool) -> None:
    """Recovery A: refused pages once more as a desktop browser."""
    if crawl.fetcher.ua != UA_DEFAULT:  # the user chose one, or the crawl already restarted with it
        return
    crawl.fetcher.ua = UA_BROWSER
    try:
        again(crawl, pool, "retry_browser_ua", lambda e: e["status"] in REFUSED_STATUS)
    finally:
        crawl.fetcher.ua = UA_DEFAULT


def recover_failed(crawl: Crawl, pool) -> None:
    """Recovery B: up to two more slow passes over failed pages, while they still save something."""
    for number in (1, 2):
        before = len(crawl.pages)
        tried = again(crawl, pool, "retry_failed", lambda e: e["status"] in RETRYABLE
                      and not proxy_refused(e["error"]), **{"pass": number})
        if not tried or len(crawl.pages) == before:
            return


def recover_javascript(crawl: Crawl, pool) -> None:
    """Recovery C, after the crawl: render the pages still refused, then thin pages that look like a JavaScript app."""
    if not crawl.renderer:
        return
    mode = crawl.o.render
    refused = sorted((e for e in crawl.errors if e["status"] in REFUSED_STATUS and crawl.may_recover(e["url"])),
                     key=lambda e: e["url"])
    if refused and not crawl.out_of_time():
        step = crawl.begin("render_refused", renderer=mode, tried=0)
        for error in refused:
            if crawl.out_of_time():
                break
            step["tried"] += 1
            page = crawl.render(error["url"])
            # a browser shows no status code, so a block page has to be told by what it says
            if not page or page.raw_words < crawl.o.shell_words or BLOCK_PAGE.search(page.title):
                continue
            item = crawl.failed_items[error["url"]]
            page.depth, page.found_by = item[1], item[4]
            page.source, page.rendered = "rendered:" + mode, True
            crawl.errors.remove(error)
            crawl.take({"page": page, "requested": error["url"]})
        crawl.crawl_queue(pool)
    thin = thin_app_pages(crawl)
    if thin and not crawl.out_of_time():
        step = crawl.begin("render_thin", renderer=mode, tried=0)
        for page in thin:
            if crawl.out_of_time():
                break
            step["tried"] += 1
            rendered = crawl.render(page.url)
            if not rendered or rendered.raw_words <= page.raw_words or rendered.raw_words < 1.5 * page.raw_words:
                continue
            better = crawl.adopt(rendered, page)
            better.step = step
            crawl.pages[crawl.pages.index(page)] = better
            crawl.follow(better)
        crawl.crawl_queue(pool)


def thin_app_pages(crawl: Crawl) -> list[Page]:
    """Pages with JavaScript-app markers and little text once shared text is gone, not yet rendered."""
    trial = [copy.copy(p) for p in crawl.pages]  # split_shared gives each page a new block list
    if not crawl.o.keep_shared:
        split_shared(trial)
    thin = [page for page, cut in zip(crawl.pages, trial)
            if page.js_markers and not page.rendered and crawl.may_recover(page.url)
            and count_words(render_blocks(cut.blocks)) < crawl.o.thin_words]
    return sorted(thin, key=lambda p: p.url)


# ── probe ───────────────────────────────────────────────────────────────────

def probe(start: str, opts) -> str:
    start = clean_url(start if "://" in start else "https://" + start)
    if not start:
        raise SystemExit("not an http(s) URL")
    fetcher = Fetcher(ua=opts.user_agent, timeout=opts.timeout, delay=opts.delay)
    origin = origin_of(start)
    scope = Scope(start)
    lines = [f"== probe {start} =="]
    r = fetcher.get(start)
    if r.status != 200:
        lines.append(f"start page: HTTP {r.status or 'network error'} {r.error or ''}".rstrip())
        lines.append(PROXY_HINT if proxy_refused(r.error) else
                     "try --browser-ua; if the site still refuses, see the skill's Fallbacks table")
        return "\n".join(lines)
    page = Page(clean_url(r.final) or start, r.text())
    server = r.headers.get("server", "?")
    gen = re.search(r"""<meta[^>]+name=["']generator["'][^>]+content=["']([^"']+)""", r.text(), re.I)
    lines.append(f"start page: 200, {len(r.body):,} bytes, {page.raw_words} words of text, lang {page.lang or '?'}, "
                 f"server {server}" + (f", generator {gen.group(1)}" if gen else ""))
    if clean_url(r.final) and url_key(r.final) != url_key(start):
        lines.append(f"redirects to: {r.final}")
    if page.shell:
        lines.append("SHELL: the HTML has almost no text" + (" and has JavaScript-app markers" if page.js_markers else "")
                     + (" (but embedded JSON data was found)" if page.source == "embedded-json" else "")
                     + " -> plan on --render chrome")
    robots, sitemaps, delay = load_robots(fetcher, origin)
    blocked = robots is not None and not robots.can_fetch(ROBOTS_NAME, start)
    lines.append("robots.txt: " + ("none" if robots is None else
                                   f"{len(sitemaps)} sitemap(s) listed" + (f", crawl-delay {delay}" if delay else "")
                                   + (", DISALLOWS the start URL" if blocked else "")))
    guesses = sitemaps or [origin + p for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    urls, read, unread = read_sitemaps(fetcher, guesses, max_files=opts.max_sitemaps)
    in_scope = [u for u in urls if scope.allows(u)]
    lines.append(f"sitemaps: {read} file(s) read" + (f", {unread} not read" if unread else "")
                 + f", {len(urls):,} URLs, {len(in_scope):,} on this host")
    if in_scope:
        sec = Counter("/" + urllib.parse.urlsplit(u).path.strip("/").split("/")[0] for u in in_scope)
        lines.append("  sitemap sections: " + ", ".join(f"{k} ({v})" for k, v in sec.most_common(12)))
    wp, counts = wordpress_urls(fetcher, origin)
    if wp:
        lines.append("WordPress REST API: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    llms = load_llms(fetcher, origin)
    if llms:
        lines.append("publishes: " + ", ".join(f"{k} ({len(v):,} chars)" for k, v in llms.items())
                     + "  <- may already list or contain everything")
    links = sorted({l for l in page.links if scope.allows(l) and url_ext(l) not in ASSET_EXT | DOC_EXT})
    sec = Counter("/" + "/".join(urllib.parse.urlsplit(u).path.strip("/").split("/")[:2]) for u in links)
    lines.append(f"links on the start page: {len(links)} in scope; " + ", ".join(f"{k} ({v})" for k, v in sec.most_common(10)))
    known = {url_key(u) for u in in_scope + wp + links}
    under = [k for k in known if ("/" + k.split("/", 1)[1] if "/" in k else "/").startswith(scope.start_dir)]
    lines.append(f"known pages so far: {len(known):,} on the host, {len(under):,} under {scope.start_dir}")
    cmd = f"crawl {start}"
    if len(known) > opts.max_pages:
        lines.append(f"The host is larger than --max-pages {opts.max_pages}. Choose: --prefix <path> for one section, "
                     f"or a higher --max-pages for the whole host.")
        cmd += f" --prefix {urllib.parse.urlsplit(start).path}"
    if page.shell and page.source == "html":
        cmd += " --render chrome"
    lines.append(f"suggested: scrape_site.py {cmd}")
    lines.append(f"requests used: {fetcher.requests}")
    return "\n".join(lines)


# ── CLI ─────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="scrape_site.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--max-pages", type=int, default=300, help="most pages to fetch per site (default 300)")
        p.add_argument("--max-sitemaps", type=int, default=60, help="most sitemap files to read (default 60)")
        p.add_argument("--delay", type=float, default=0.25, help="seconds between requests (default 0.25)")
        p.add_argument("--timeout", type=float, default=20, help="seconds to wait for one response (default 20)")
        p.add_argument("--user-agent", default=UA_DEFAULT)
        p.add_argument("--browser-ua", action="store_true", help="send a desktop Chrome User-Agent (for sites that refuse the default)")

    pr = sub.add_parser("probe", help="look at a site without crawling it (about 10 requests)")
    pr.add_argument("url")
    common(pr)

    au = sub.add_parser("auto", help="the whole job: choose the scope, crawl, recover what failed")
    cr = sub.add_parser("crawl", help="fetch every page in scope and write the text")
    for p in (au, cr):
        p.add_argument("urls", nargs="+", help="start URL(s); each host gets its own folder")
        common(p)
        p.add_argument("--out", default=os.path.join("tmp", "scrape-site"), help="output root (default tmp/scrape-site)")
        p.add_argument("--prefix", help="only pages whose path starts with this, e.g. /en/products/x")
        p.add_argument("--include", help="regex a URL must match")
        p.add_argument("--exclude", help="regex a URL must not match")
        p.add_argument("--subdomains", action="store_true", help="also crawl subdomains of the start host")
        p.add_argument("--page-only", action="store_true", help="only the given URL(s), no discovery")
        p.add_argument("--urls-file", help="file of extra URLs to fetch, one per line")
        p.add_argument("--no-sitemap", action="store_true", help="skip sitemaps, the WordPress API and llms.txt")
        p.add_argument("--no-follow", action="store_true", help="do not follow links found in pages")
        p.add_argument("--max-depth", type=int, default=30, help="how many links deep to follow (default 30)")
        p.add_argument("--workers", type=int, default=4)
        p.add_argument("--time-limit", type=int, default=480, help="stop cleanly after this many seconds (default 480)")
        p.add_argument("--links", action="store_true", help="keep link targets as [text](url); default keeps the text only")
        p.add_argument("--no-alt", action="store_true", help="drop image alt text")
        p.add_argument("--keep-shared", action="store_true", help="leave menus and footers in every page")
        p.add_argument("--docs", action="store_true", help="download linked documents; PDFs also become .txt (needs pdftotext)")
        p.add_argument("--max-docs", type=int, default=200)
        if p is cr:  # `auto` decides these itself
            p.add_argument("--render", metavar="MODE", help="for shell pages: chrome (local headless) | jina (r.jina.ai) | cmd:<shell command with {url}>")
            p.add_argument("--render-all", action="store_true", help="render every page, not only shell pages")
        else:
            p.add_argument("--hosted-ok", action="store_true",
                           help="without a working local browser, render with Jina Reader (it gets the page URLs)")
        p.add_argument("--shell-words", type=int, default=50, help="fewer words than this in the raw HTML = shell page")
        p.add_argument("--thin-words", type=int, default=40)
        p.add_argument("--ignore-robots", action="store_true", help="do not honour robots.txt (only with the site owner's consent)")
        p.add_argument("--refresh", action="store_true", help="ignore the raw/ cache and fetch again")
        p.add_argument("--no-cache", action="store_true", help="do not keep raw HTML")
        p.add_argument("--json", action="store_true",
                       help="print result.json (one line per site) instead of the summary and RESULT line")
    return ap


def option_argv(opts: argparse.Namespace, url: str, **changes) -> list[str]:
    """The arguments after the script that repeat `opts` for one start URL, with `changes` applied.
    A changed option is written out even when its new value is the default."""
    commands = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    values = dict(vars(opts), **changes)
    argv = [opts.cmd, url]
    for action in commands.choices[opts.cmd]._actions:
        if not action.option_strings or action.dest == "help":
            continue
        value = values[action.dest]
        if action.dest not in changes and value == action.default:
            continue
        if action.dest == "user_agent" and values["browser_ua"]:
            continue  # --browser-ua already says it
        flag = action.option_strings[-1]
        if action.const is True:  # a switch
            argv += [flag] if value else []
        elif str(value).startswith("-"):
            argv.append(f"{flag}={value}")
        else:
            argv += [flag, str(value)]
    return argv


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    opts = build_parser().parse_args(argv)
    if opts.browser_ua:
        opts.user_agent = UA_BROWSER
    if opts.cmd == "auto":
        opts.render, opts.render_all = None, False
    if opts.cmd in ("auto", "crawl"):
        opts.extra_urls = []
        if opts.urls_file:
            with open(opts.urls_file, encoding="utf-8") as f:
                opts.extra_urls = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        if opts.render and opts.render not in ("chrome", "jina") and not opts.render.startswith("cmd:"):
            raise SystemExit("--render must be chrome, jina or cmd:<command with {url}>")
    return opts


def main(argv: list[str] | None = None) -> int:
    opts = parse_args(argv)
    if opts.cmd == "probe":
        print(probe(opts.url, opts))
        return 0
    code = 0
    mode = pick_render_mode(opts.hosted_ok) if opts.cmd == "auto" else None
    for start in opts.urls:
        crawl = auto(start, opts, mode) if opts.cmd == "auto" else Crawl(start, opts).run()
        result = crawl.result()
        if opts.json:
            print(json.dumps(result), flush=True)
        else:
            print(crawl.summary())
            print(f"RESULT {result['status']} [{', '.join(result['reasons'])}] -> "
                  f"{os.path.join(crawl.out, 'result.json')}\n", flush=True)
        code = max(code, EXIT_CODES[result["status"]])
    return code


if __name__ == "__main__":
    sys.exit(main())
