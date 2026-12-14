# Part of scripts/sb-agents-dash.py: Chrome's open tabs in the memory modal's Apps list.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Chrome tabs ────────────────────────────────────────────────────────────
# With Google Chrome open in the Apps list, the modal lists Chrome's tabs
# above its processes, by window when there are several, and K / x closes
# the tab (or window) under the cursor.
#
# Chrome is asked through its own scripting interface, with osascript: the
# way pr_links.py opens a PR in a logged-in window. The first time, macOS
# asks whether the terminal may control Chrome. Chrome does not say which
# process a tab runs in, so a tab row has no memory figure.

# SB_AGENTS_OSASCRIPT_BIN: a stand-in to run in its place (the frame checks
# use one, so no real Chrome is asked or changed).
OSASCRIPT = os.environ.get("SB_AGENTS_OSASCRIPT_BIN") or "/usr/bin/osascript"
CHROME_BUNDLES = (
    "Google Chrome.app", "Google Chrome Beta.app",
    "Google Chrome Dev.app", "Google Chrome Canary.app",
)
CHROME_TABS_REFRESH_SECS = 3
CHROME_TABS_RETRY_SECS = 15  # after a failed read
CHROME_SCRIPT_TIMEOUT = 10
CHROME_ACTIVE_MARK = "● "  # the tab a window shows
CHROME_TAB_INDENT = 13  # where an app's name starts in its row
CHROME_HOST_MAX_CELLS = 30

ROW_TAB = "tab"
ROW_TAB_WINDOW = "tab_win"
ROW_TAB_NOTE = "tab_note"
CHROME_TAB_ROWS = (ROW_TAB, ROW_TAB_WINDOW)

CHROME_ERR_AUTOMATION = (
    "macOS blocks this. Allow your terminal to control Google Chrome in "
    "System Settings › Privacy & Security › Automation"
)
CHROME_ERR_TIMEOUT = "Chrome did not answer"
CHROME_ERR_NOT_RUNNING = "Chrome is not running"
CHROME_ERR_UNREACHABLE = "Chrome could not be reached"
CHROME_ERR_NOT_MACOS = "tabs can be read on macOS only"

# JavaScript for Automation, run as `osascript -l JavaScript - <args>`.
# Each prints one JSON object. Three reads a window (every id, title and URL
# in one go), so a hundred tabs cost no more than one.
_CHROME_TABS_JXA = r'''
function run(argv) {
    try {
        var app = Application(argv[0]);
        if (!app.running()) { return JSON.stringify({error: "not-running"}); }
        var out = [], errors = [];
        var count = app.windows.length;
        for (var i = 0; i < count; i++) {
            try {
                var w = app.windows[i];
                var win = {
                    id: String(w.id()), mode: "", name: "", active: 0,
                    ids: w.tabs.id().map(String),
                    titles: w.tabs.title(),
                    urls: w.tabs.url()
                };
                try { win.active = w.activeTabIndex(); } catch (e) {}
                try { win.mode = String(w.mode()); } catch (e) {}
                try { win.name = String(w.givenName() || ""); } catch (e) {}
                out.push(win);
            } catch (e) {
                errors.push(String(e) + " (" + e.errorNumber + ")");
            }
        }
        if (!out.length && errors.length) {
            return JSON.stringify({error: errors[0]});
        }
        return JSON.stringify({windows: out});
    } catch (e) {
        return JSON.stringify({error: String(e) + " (" + e.errorNumber + ")"});
    }
}
'''

# argv: bundle, window id, tab ids. A tab is found again by its id when the
# script runs, never by the position it had when it was listed.
_CHROME_CLOSE_JXA = r'''
function run(argv) {
    try {
        var app = Application(argv[0]);
        if (!app.running()) { return JSON.stringify({error: "not-running"}); }
        var windowId = argv[1], want = {}, closed = [];
        for (var a = 2; a < argv.length; a++) { want[argv[a]] = true; }
        var count = app.windows.length;
        for (var i = 0; i < count; i++) {
            var w = app.windows[i];
            if (String(w.id()) !== windowId) { continue; }
            var ids = w.tabs.id().map(String);
            for (var j = ids.length - 1; j >= 0; j--) {
                if (!want[ids[j]]) { continue; }
                var tab = w.tabs[j], title = "";
                try { title = String(tab.title() || ""); } catch (e) {}
                tab.close();
                closed.push(title);
            }
            break;
        }
        return JSON.stringify({closed: closed.reverse()});
    } catch (e) {
        return JSON.stringify({error: String(e) + " (" + e.errorNumber + ")"});
    }
}
'''


def chrome_tabs_supported() -> bool:
    return sys.platform == "darwin"


def is_chrome_app(group) -> bool:
    """True for the Apps-list row of Google Chrome (any release channel)."""
    return bool(group.get("app")) and (
        os.path.basename(group.get("bundle") or "") in CHROME_BUNDLES
    )


def chrome_error_text(raw) -> str:
    """What to show for an osascript failure or a script's own error."""
    raw = (raw or "").strip()
    if "-1743" in raw or "Not authorized" in raw:
        return CHROME_ERR_AUTOMATION
    if raw == "not-running":
        return CHROME_ERR_NOT_RUNNING
    if "-1712" in raw:
        return CHROME_ERR_TIMEOUT
    if "-600" in raw or "-609" in raw:
        return CHROME_ERR_UNREACHABLE
    last = raw.splitlines()[-1].strip() if raw else ""
    return _clean_tab_text(last)[:120] or CHROME_ERR_UNREACHABLE


def _run_chrome_script(script, args, run=None):
    """Run one of the scripts above. (its JSON object, "") or (None, why)."""
    try:
        res = (run or subprocess.run)(
            [OSASCRIPT, "-l", "JavaScript", "-", *args],
            input=script, capture_output=True, timeout=CHROME_SCRIPT_TIMEOUT,
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return None, CHROME_ERR_TIMEOUT
    except (OSError, subprocess.SubprocessError):
        return None, CHROME_ERR_UNREACHABLE
    if res.returncode != 0:
        return None, chrome_error_text(res.stderr)
    try:
        data = json.loads(res.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return None, "Chrome's answer could not be read"
    if data.get("error"):
        return None, chrome_error_text(str(data["error"]))
    return data, ""


def _clean_tab_text(text) -> str:
    """One line with no control characters."""
    text = text if isinstance(text, str) else ""
    text = "".join(" " if unicodedata.category(c) == "Cc" else c for c in text)
    return " ".join(text.split())


def parse_chrome_tabs(data) -> list:
    """The tab script's answer as windows, front to back:
    [{id, index (from 1), incognito, name (given by the user, usually ''),
    tabs: [{id, title, url, active}]}]. A window with no tab is left out."""
    windows = []
    raw_windows = data.get("windows")
    for raw in raw_windows if isinstance(raw_windows, list) else []:
        if not isinstance(raw, dict):
            continue
        ids, titles, urls = (
            raw.get(key) if isinstance(raw.get(key), list) else []
            for key in ("ids", "titles", "urls")
        )
        tabs = [
            {
                "id": str(tab_id),
                "title": _clean_tab_text(titles[i]) if i < len(titles) else "",
                "url": _clean_tab_text(urls[i]) if i < len(urls) else "",
                "active": raw.get("active") == i + 1,
            }
            for i, tab_id in enumerate(ids)
        ]
        if not tabs:
            continue
        windows.append({
            "id": str(raw.get("id")), "index": len(windows) + 1,
            "incognito": raw.get("mode") == "incognito",
            "name": _clean_tab_text(raw.get("name")), "tabs": tabs,
        })
    return windows


def chrome_tabs(bundle, run=None) -> dict:
    """The open tabs of the Chrome at `bundle`: {windows, error}. `error`
    is '' or a line to show in place of the tabs."""
    if not chrome_tabs_supported():
        return {"windows": [], "error": CHROME_ERR_NOT_MACOS}
    data, error = _run_chrome_script(_CHROME_TABS_JXA, [bundle], run)
    if data is None:
        return {"windows": [], "error": error}
    return {"windows": parse_chrome_tabs(data), "error": ""}


def close_chrome_tabs(bundle, window_id, tab_ids, run=None) -> dict:
    """Close tabs of one window: {closed: [title of each tab closed], error}.
    A tab that is no longer there is not an error; it is just not in
    `closed`. Closing a window's last tab closes the window."""
    if not chrome_tabs_supported():
        return {"closed": [], "error": CHROME_ERR_NOT_MACOS}
    data, error = _run_chrome_script(
        _CHROME_CLOSE_JXA, [bundle, str(window_id), *map(str, tab_ids)], run,
    )
    if data is None:
        return {"closed": [], "error": error}
    closed = data.get("closed")
    return {
        "closed": [
            _clean_tab_text(t) for t in (closed if isinstance(closed, list) else [])
        ],
        "error": "",
    }


def _chrome_tabs_start(fn) -> None:
    """Run `fn` off the draw loop. Tests replace this to run it at once."""
    threading.Thread(target=fn, daemon=True).start()


class ChromeTabsWatch:
    """One Chrome's tab list, read in a thread so the modal never waits on
    Chrome (or on the macOS permission prompt). poll() on every frame
    starts a read when the last one is old enough; `result` is the newest
    chrome_tabs() answer, None before the first."""

    def __init__(self, bundle):
        self.bundle = bundle
        self.result = None
        self.busy = False
        self.due = 0.0
        self._again = False

    def poll(self) -> None:
        if self.busy or time.monotonic() < self.due:
            return
        self.busy = True
        self._again = False
        _chrome_tabs_start(self._read)

    def refresh(self) -> None:
        """Read again at the next poll, also when a read is in flight (its
        answer may be from before whatever changed)."""
        self.due = 0.0
        self._again = True

    def _read(self) -> None:
        try:
            result = chrome_tabs(self.bundle)
        except Exception:
            result = {"windows": [], "error": CHROME_ERR_UNREACHABLE}
        self.result = result
        if not self._again:
            wait = (
                CHROME_TABS_RETRY_SECS if result["error"]
                else CHROME_TABS_REFRESH_SECS
            )
            self.due = time.monotonic() + wait
        self.busy = False


# ── Rows ───────────────────────────────────────────────────────────────────

def tab_host(url) -> str:
    """The site of a tab's URL: its host for a web page, else the URL."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    if parts.scheme in ("http", "https") and parts.hostname:
        host = parts.hostname
        return host[4:] if host.startswith("www.") else host
    return url


def chrome_window_label(win) -> str:
    count = len(win["tabs"])
    label = f"Window {win['index']} · {count} tab{'s' if count != 1 else ''}"
    if win.get("incognito"):
        label += " · incognito"
    if win.get("name"):
        label += f" · {win['name']}"
    return label


def chrome_tab_rows(result, group, cells) -> list:
    """Memory-modal rows for Chrome's tabs, to go under its app row.

    `result` is a chrome_tabs() answer, None while the first is read. A
    note that does not fit `cells` is wrapped. Rows: (ROW_TAB_NOTE, text,
    False), (ROW_TAB_WINDOW, window, ctx, True) and (ROW_TAB, tab, window,
    ctx, True); the last item says whether the cursor stops there, as on
    every row of the modal. `ctx` is {bundle, group, depth}: the app the
    row belongs to and how far the tab is stepped in. Windows get a row of
    their own only when there are two or more.
    """
    def notes(text):
        return [
            (ROW_TAB_NOTE, line, False)
            for line in wrap_cells(text, max(20, cells))
        ]

    if result is None:
        return notes("Tabs: asking Chrome…")
    if result["error"]:
        return notes(f"Tabs: {result['error']}")
    windows = result["windows"]
    if not windows:
        return notes("Tabs: none open")
    total = sum(len(w["tabs"]) for w in windows)
    by_window = len(windows) > 1
    head = f"Tabs ({total} in {len(windows)} windows)" if by_window else f"Tabs ({total})"
    ctx = {
        "bundle": group.get("bundle") or "", "group": group["name"],
        "depth": 1 if by_window else 0,
    }
    rows = notes(head)
    for win in windows:
        if by_window:
            rows.append((ROW_TAB_WINDOW, win, ctx, True))
        rows.extend((ROW_TAB, tab, win, ctx, True) for tab in win["tabs"])
    return rows


def mem_row_key(row):
    """What a tab or window row stands for, so the cursor can follow it
    when the list is read again. None for every other row."""
    if row[0] == ROW_TAB:
        return (ROW_TAB, row[3]["bundle"], row[2]["id"], row[1]["id"])
    if row[0] == ROW_TAB_WINDOW:
        return (ROW_TAB_WINDOW, row[2]["bundle"], row[1]["id"])
    return None


def follow_mem_row(vis, cursor, key) -> int:
    """The cursor for `vis`: on the row with `key` when the row under
    `cursor` is another one and that row is still listed."""
    if key is None or (cursor < len(vis) and mem_row_key(vis[cursor]) == key):
        return cursor
    for i, row in enumerate(vis):
        if mem_row_key(row) == key:
            return i
    return cursor


def chrome_tab_title(tab) -> str:
    return tab.get("title") or tab.get("url") or "(no title)"


def chrome_tab_cells(tab, depth, cells) -> tuple:
    """A tab row as (lead, host, tail), `cells` wide together: the indent,
    the active-tab mark and the title; the site, drawn dim; the padding.
    The title is cut first, and the site is left out on a narrow box."""
    title = chrome_tab_title(tab)
    host = fit_cells(tab_host(tab.get("url") or ""), CHROME_HOST_MAX_CELLS)
    lead = " " * (CHROME_TAB_INDENT + 2 * depth) + (
        CHROME_ACTIVE_MARK if tab.get("active") else "  "
    )
    room = cells - display_width(lead)
    if host == title or room - display_width(host) - 2 < 16:
        host = ""
    title_cells = room - (display_width(host) + 2 if host else 0)
    if display_width(title) > title_cells:
        title = fit_cells(title, title_cells - 1) + "…"
    lead = fit_cells(lead + title + ("  " if host else ""), cells)
    host = fit_cells(host, cells - display_width(lead))
    tail = " " * (cells - display_width(lead) - display_width(host))
    return lead, host, tail


def close_tabs_request(row):
    """What K / x on a tab or window row asks to close:
    (bundle, window id, tab ids, confirm title, confirm items)."""
    if row[0] == ROW_TAB:
        tab, win, ctx = row[1], row[2], row[3]
        items = [chrome_tab_title(tab)]
        if tab.get("url") and tab["url"] != items[0]:
            items.append(tab["url"])
        return ctx["bundle"], win["id"], [tab["id"]], "Close this Chrome tab?", items
    win, ctx = row[1], row[2]
    count = len(win["tabs"])
    title = (
        f"Close Chrome window {win['index']} "
        f"({count} tab{'s' if count != 1 else ''})?"
    )
    return (
        ctx["bundle"], win["id"], [t["id"] for t in win["tabs"]], title,
        [chrome_tab_title(t) for t in win["tabs"]],
    )


def close_tabs_message(result, asked) -> str:
    """The line to flash after close_chrome_tabs() was asked for `asked` tabs."""
    if result["error"]:
        return f"Could not close: {result['error']}"
    closed = result["closed"]
    if not closed:
        return "Already closed" if asked == 1 else "Those tabs are already closed"
    if asked == 1:
        return f"Closed tab: {closed[0] or '(no title)'}"
    if len(closed) < asked:
        return f"Closed {len(closed)} of {asked} tabs (the rest were gone)"
    return f"Closed {len(closed)} tabs"
