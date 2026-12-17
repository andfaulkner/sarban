# Part of scripts/sb-agents-dash.py: the branch modal (the branch name on the Jobs title line).
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Branch modal ────────────────────────────────────────────────────────────
# Enter, Space or a click on the branch name after `🌿` on the Jobs title
# line opens a box over the dashboard with two tabs. Branches lists every
# branch of the repo the dash runs in (the _branches data layer, read when
# the box opens and after `r`), in one of three sorts, and Enter switches to
# the one under the cursor. Tags lists the tags. Nothing is fetched or pushed.

BRANCH_TAB_BRANCHES, BRANCH_TAB_TAGS = "branches", "tags"
BRANCH_TABS = (BRANCH_TAB_BRANCHES, BRANCH_TAB_TAGS)
BRANCH_TAB_LABELS = {BRANCH_TAB_BRANCHES: "Branches", BRANCH_TAB_TAGS: "Tags"}
BRANCH_PREF_SORT = "branch_sort"
BRANCH_PREF_REMOTES = "branch_show_remotes"
BRANCH_AUTHOR_CELLS = 16
BRANCH_LIST_TOP = 3          # title, rule, count / filter line, then the list
BRANCH_TAGS_PLACEHOLDER = "Tags are not listed yet."
BRANCH_MERGE_NOT_BUILT = "Merge is not built yet"


def branch_tab_segments(tab):
    """The Branches / Tags switch as [(text, tab, is_active)]; the open tab
    in brackets, every text the same width whichever is open."""
    return [
        (f"[{BRANCH_TAB_LABELS[t]}]" if t == tab else f" {BRANCH_TAB_LABELS[t]} ",
         t, t == tab)
        for t in BRANCH_TABS
    ]


def branch_prefs(prefs):
    """(sort mode, show remotes) from the dash prefs, with defaults."""
    sort = (prefs or {}).get(BRANCH_PREF_SORT)
    if sort not in _branches.SORT_MODES:
        sort = _branches.SORT_MODES[0]
    return sort, bool((prefs or {}).get(BRANCH_PREF_REMOTES, False))


def branch_when(branch, mode):
    """The unix time the sort `mode` orders `branch` by (the last commit for
    alphabetical)."""
    commit = branch.get("commit_at") or 0
    if mode == _branches.SORT_OPENED:
        return max(branch.get("opened_at") or 0, commit)
    if mode == _branches.SORT_CREATED:
        return branch.get("created_at") or commit
    return commit


def branch_filter(branches, query):
    """The branches whose name fuzzy-matches `query`, in their order."""
    query = (query or "").strip()
    if not query:
        return list(branches)
    return [b for b in branches if fuzzy_match(query, b.get("name", ""))]


def branch_columns(branches, width):
    """(name cells, author cells) for rows `width` cells wide."""
    names = max((display_width(b.get("name", "")) for b in branches), default=4)
    authors = max((display_width(b.get("author", "")) for b in branches), default=0)
    return (max(4, min(names, max(12, width * 2 // 5))),
            min(authors, BRANCH_AUTHOR_CELLS))


def _branch_pad(text, cells):
    text = fit_cells(text or "", cells)
    return text + " " * max(0, cells - display_width(text))


def branch_row_cells(branch, mode, name_w, author_w, width, now=None):
    """One list row as [(text, kind)], kinds mark / name / age / author /
    subject; the texts together are exactly `width` cells."""
    cells = [
        (" ● " if branch.get("current") else "   ", "mark"),
        (_branch_pad(branch.get("name", ""), name_w), "name"),
        ("  " + f"{_branches.age_text(branch_when(branch, mode), now):>4}", "age"),
    ]
    if author_w:
        cells.append(("  " + _branch_pad(branch.get("author", ""), author_w), "author"))
    used = sum(display_width(t) for t, _ in cells)
    rest = max(0, width - used)
    cells.append((_branch_pad("  " + (branch.get("subject") or ""), rest), "subject"))
    out, left = [], width
    for text, kind in cells:
        text = fit_cells(text, left)
        if text:
            out.append((text, kind))
        left -= display_width(text)
    return out


def branch_count_text(shown, total):
    """`12 branches`, or `3 of 12` while a filter hides some."""
    if shown == total:
        return f"{total} branch" + ("" if total == 1 else "es")
    return f"{shown} of {total}"


def branch_footer(tab, width, filtering=False):
    """The footer hint for the open tab, most important parts kept."""
    if filtering:
        parts = [("type to filter", 0), ("Enter=done", 1), ("Esc=clear", 2),
                 ("↑/↓=move", 3)]
    elif tab == BRANCH_TAB_TAGS:
        parts = [("Tab=branches", 1), ("Esc=close", 0)]
    else:
        parts = [("Enter=switch", 0), ("m=merge into…", 6), ("s=sort", 2),
                 ("r=remotes", 3), ("Tab=tags", 5), ("/=filter", 4),
                 ("c=copy", 7), ("Esc=close", 1)]
    return fit_hint(parts, width)


class DashBranchMixin:
    def _branch_working_jobs(self):
        """Jobs in this folder whose shown state (the State column) is
        working."""
        activity = getattr(self, "activity_map", None) or {}
        try:
            jobs = self._scoped_jobs()
        except Exception:
            return 0
        return sum(
            1 for j in jobs
            if _helper.effective_state(j, activity.get(j.get("_id"))) == "working"
        )

    def _branch_save_pref(self, key, value):
        try:
            prefs = _load_dash_prefs()
            prefs[key] = value
            _save_dash_prefs(prefs)
        except (OSError, TypeError, ValueError):
            pass

    def _branch_switch(self, cwd, branch, redraw):
        """Enter on a branch. Returns True when the switch happened (the
        modal then closes), else a note for the count line or ""."""
        name = branch.get("name", "")
        if branch.get("current"):
            return f"Already on {name}"
        dirty = _branches.dirty_files(cwd) or []
        working = self._branch_working_jobs()
        if dirty or working:
            lines = []
            if dirty:
                lines.append(f"{len(dirty)} tracked file{'s' if len(dirty) != 1 else ''}"
                             " with uncommitted changes.")
            if working:
                lines.append(f"{working} job{'s' if working != 1 else ''} in this folder"
                             f" {'are' if working != 1 else 'is'} working.")
            lines.append("Git refuses a switch that would overwrite changes.")
            pick = self._choice_dialog(
                f"Switch to {name}?", lines,
                [("switch", "Switch", ""), ("cancel", "Cancel", "")],
                default=1 if working else 0,
            )
            if pick != "switch":
                return ""
        redraw(f"Switching to {name}…")
        res = _branches.switch_branch(cwd, branch) or {}
        if res.get("ok"):
            self._branch_cache = (0.0, "")
            self.flash_msg = f"Switched to {res.get('branch') or name}"
            return True
        self._show_text_modal(
            f"Could not switch to {name}",
            [("git", res.get("message") or "git switch failed")],
        )
        return ""

    def _action_branch_modal(self):
        """The branch modal: Branches and Tags tabs over the live dashboard.

        Branches: every branch (●  on the current one), sorted by `s`
        (last opened, date created, alphabetical; dash pref branch_sort),
        remote branches shown with `r` (branch_show_remotes), `/` filters
        by name, `c` copies the name, Enter or a double click switches.
        Tab / Shift-Tab or a click on the switch flip the tab. Esc clears
        the filter, then closes; q closes."""
        cwd = self._project_dir()
        if not _branches.is_repo(cwd):
            self.flash_msg = "Not a git repository"
            return
        sort, remotes = branch_prefs(_load_dash_prefs())
        tab = BRANCH_TAB_BRANCHES
        query, filtering = "", False
        cursor, scroll, note = 0, 0, ""
        keep = None              # name the cursor stays on across a re-read
        click_mask = (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                      | curses.BUTTON1_DOUBLE_CLICKED)
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def read():
            return _branches.list_branches(cwd, remotes=remotes) or []

        every = read()
        listed, spans, list_h = [], [], 1

        def draw(line_note):
            nonlocal listed, spans, list_h, cursor, scroll
            sh, sw = self.scr.getmaxyx()
            h, w, put = self._menu_frame(rows=sh, cols=sw)
            list_h = max(1, h - BRANCH_LIST_TOP - 2)
            # Title row: " Git", the tab switch, the sort and remotes.
            spans = []
            x = 0
            put(0, x, " Git  ", curses.A_BOLD)
            x += 6
            for text, seg_tab, active in branch_tab_segments(tab):
                put(0, x, text, curses.A_REVERSE | curses.A_BOLD if active else 0)
                spans.append((x, x + display_width(text), ("tab", seg_tab)))
                x += display_width(text) + 1
            if tab == BRANCH_TAB_BRANCHES:
                for text, what in ((f" sort: {_branches.SORT_LABELS[sort]}", "sort"),
                                   (f" remotes: {'on' if remotes else 'off'}", "remotes")):
                    put(0, x + 1, text, dim)
                    spans.append((x + 1, x + 1 + display_width(text), (what, None)))
                    x += 1 + display_width(text)
            put(1, 0, "─" * w, curses.A_DIM)
            put(h - 2, 0, "─" * w, curses.A_DIM)
            put(h - 1, 0, branch_footer(tab, w, filtering), dim)
            if tab == BRANCH_TAB_TAGS:
                listed = []
                put(BRANCH_LIST_TOP, 1, BRANCH_TAGS_PLACEHOLDER, dim)
                if line_note:
                    put(2, 1, line_note, curses.color_pair(C_GREEN) | curses.A_BOLD)
                self.scr.refresh()
                return
            listed = branch_filter(_branches.sort_branches(every, sort), query)
            if keep is not None:
                names = [b.get("name") for b in listed]
                if keep in names:
                    cursor = names.index(keep)
            cursor = max(0, min(cursor, len(listed) - 1))
            if cursor < scroll:
                scroll = cursor
            if cursor >= scroll + list_h:
                scroll = cursor - list_h + 1
            scroll = max(0, min(scroll, max(0, len(listed) - list_h)))
            count = branch_count_text(len(listed), len(every))
            if filtering or query:
                head = f" /{query}" + ("▏" if filtering else "")
                put(2, 0, head, curses.color_pair(C_CYAN) if filtering else 0)
                put(2, display_width(head) + 2, count, dim)
            else:
                put(2, 0, " " + count, dim)
            if line_note:
                put(2, max(0, w - display_width(line_note) - 1), line_note,
                    curses.color_pair(C_GREEN) | curses.A_BOLD)
            name_w, author_w = branch_columns(listed, w)
            now = time.time()
            for i in range(list_h):
                ri = scroll + i
                if ri >= len(listed):
                    break
                b = listed[ri]
                is_cur = ri == cursor
                bx = 0
                for text, kind in branch_row_cells(b, sort, name_w, author_w, w, now):
                    attr = 0
                    if kind == "mark":
                        attr = curses.color_pair(C_GREEN) | curses.A_BOLD
                    elif kind == "name" and b.get("remote"):
                        attr = dim
                    elif kind in ("age", "author", "subject"):
                        attr = dim
                    if is_cur:
                        attr = curses.A_REVERSE | (attr & curses.A_BOLD)
                    put(BRANCH_LIST_TOP + i, bx, text, attr)
                    bx += display_width(text)
            if not listed:
                put(BRANCH_LIST_TOP, 1, "No branch matches" if query else "No branches", dim)
            self.scr.refresh()

        # The cursor opens on the current branch.
        start = _branches.sort_branches(every, sort)
        for i, b in enumerate(start):
            if b.get("current"):
                cursor = i
                break

        def cur_branch():
            return listed[cursor] if 0 <= cursor < len(listed) else None

        def move(to):
            nonlocal cursor, keep
            cursor = max(0, min(to, len(listed) - 1)) if listed else 0
            b = cur_branch()
            keep = b.get("name") if b else None

        while True:
            draw(note)
            ch = self._getch()
            if ch == -1:
                continue
            note = ""
            b = cur_branch()
            keep = b.get("name") if b else None
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "[Z":
                    ch = curses.KEY_BTAB
                elif seq != "":
                    continue
                elif filtering or query:
                    query, filtering = "", False
                    continue
                else:
                    return
            if filtering and tab == BRANCH_TAB_BRANCHES:
                if ch in (10, 13, curses.KEY_ENTER):
                    filtering = False
                    continue
                if ch in (127, 8, curses.KEY_BACKSPACE):
                    query = query[:-1]
                    continue
                if 32 <= ch < 127:
                    query += chr(ch)
                    cursor, scroll, keep = 0, 0, None
                    continue
            if ch in (9, curses.KEY_BTAB):
                tab = BRANCH_TABS[(BRANCH_TABS.index(tab) + 1) % len(BRANCH_TABS)]
                filtering = False
                continue
            if ch == ord("q"):
                return
            if ch == curses.KEY_MOUSE:
                try:
                    _id, mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    move(cursor - 3)
                    continue
                if self._is_wheel_down(bstate):
                    move(cursor + 3)
                    continue
                if not bstate & click_mask:
                    continue
                if my == 0:
                    hit = next((what for x0, x1, what in spans if x0 <= mx < x1), None)
                    if hit and hit[0] == "tab":
                        tab = hit[1]
                    elif hit and hit[0] == "sort":
                        ch = ord("s")
                    elif hit and hit[0] == "remotes":
                        ch = ord("r")
                    if ch == curses.KEY_MOUSE:
                        continue
                elif (tab == BRANCH_TAB_BRANCHES
                        and BRANCH_LIST_TOP <= my < BRANCH_LIST_TOP + list_h
                        and scroll + my - BRANCH_LIST_TOP < len(listed)):
                    move(scroll + my - BRANCH_LIST_TOP)
                    if not bstate & curses.BUTTON1_DOUBLE_CLICKED:
                        continue
                    ch = 10
                else:
                    continue
            if tab != BRANCH_TAB_BRANCHES:
                continue
            b = cur_branch()         # a click may have moved the cursor
            if ch in (curses.KEY_UP, ord("k")):
                move(cursor - 1)
            elif ch in (curses.KEY_DOWN, ord("j")):
                move(cursor + 1)
            elif ch == curses.KEY_PPAGE:
                move(cursor - list_h)
            elif ch == curses.KEY_NPAGE:
                move(cursor + list_h)
            elif ch == curses.KEY_HOME:
                move(0)
            elif ch == curses.KEY_END:
                move(len(listed) - 1)
            elif ch == ord("s"):
                sort = _branches.SORT_MODES[
                    (_branches.SORT_MODES.index(sort) + 1) % len(_branches.SORT_MODES)]
                self._branch_save_pref(BRANCH_PREF_SORT, sort)
            elif ch == ord("r"):
                remotes = not remotes
                self._branch_save_pref(BRANCH_PREF_REMOTES, remotes)
                every = read()
            elif ch == ord("/"):
                filtering = True
            elif ch == ord("c") and b:
                ok = _copy_to_clipboard(b.get("name", ""))
                note = f"Copied {b.get('name')}" if ok else "Could not copy"
            elif ch == ord("m"):
                note = BRANCH_MERGE_NOT_BUILT
            elif ch in (10, 13, curses.KEY_ENTER) and b:
                done = self._branch_switch(cwd, b, draw)
                if done is True:
                    return
                note = done
