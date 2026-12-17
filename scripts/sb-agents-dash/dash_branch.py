# Part of scripts/sb-agents-dash.py: the branch modal (the branch name on the Jobs title line).
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Branch modal ────────────────────────────────────────────────────────────
# Enter, Space or a click on the branch name after `🌿` on the Jobs title
# line opens a box over the dashboard with two tabs. Branches lists every
# branch of the repo the dash runs in (the _branches data layer, read when
# the box opens and after `r`), in one of three sorts; Enter switches to the
# one under the cursor, `m` merges the current branch into another (asking
# first whether to pull that one), then leaves it checked out, `p` pulls
# main (else master), and `d` deletes the branch under the cursor (local
# only or remote only, never both; warns when unmerged). Tags lists the tags
# and marks the latest one in the history of HEAD. A pull only fast-forwards.

BRANCH_TAB_BRANCHES, BRANCH_TAB_TAGS = "branches", "tags"
BRANCH_TABS = (BRANCH_TAB_BRANCHES, BRANCH_TAB_TAGS)
BRANCH_TAB_LABELS = {BRANCH_TAB_BRANCHES: "Branches", BRANCH_TAB_TAGS: "Tags"}
BRANCH_PREF_SORT = "branch_sort"
BRANCH_PREF_REMOTES = "branch_show_remotes"
BRANCH_PREF_TAG_SORT = "branch_tag_sort"
BRANCH_AUTHOR_CELLS = 16
BRANCH_MERGED_CELLS = 10     # "not merged", the widest text of the merged column
BRANCH_LIST_TOP = 3          # title, rule, count / filter line, then the list
BRANCH_TAG_LIST_TOP = 4      # title, rule, latest-tag header, count / filter line
BRANCH_CONFLICT_FILES = 5    # conflicted files named in the conflict question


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


def branch_tag_pref(prefs):
    """The Tags tab's sort mode from the dash prefs (newest by default)."""
    sort = (prefs or {}).get(BRANCH_PREF_TAG_SORT)
    return sort if sort in _branches.TAG_SORT_MODES else _branches.TAG_SORT_MODES[0]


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
    """The branches (or tags) whose name fuzzy-matches `query`, in their order."""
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


def branch_merged_text(branch):
    """The merged column: `merged` / `not merged` into the merge base, `base`
    on the base itself (its `merged` is None)."""
    merged = branch.get("merged")
    if merged is None:
        return "base"
    return "merged" if merged else "not merged"


def branch_base_text(base):
    """What the count line says about the merged column's base branch."""
    if not base:
        return "no main or master: merged not shown"
    return f"merged into: {base.get('name')}"


def _branch_pad(text, cells):
    text = fit_cells(text or "", cells)
    return text + " " * max(0, cells - display_width(text))


def _branch_fit_row(cells, width):
    """Cut [(text, kind)] so the texts together are `width` cells; the last
    cell is padded to fill the rest."""
    used = sum(display_width(t) for t, _ in cells[:-1])
    last_text, last_kind = cells[-1]
    cells = cells[:-1] + [(_branch_pad(last_text, max(0, width - used)), last_kind)]
    out, left = [], width
    for text, kind in cells:
        text = fit_cells(text, left)
        if text:
            out.append((text, kind))
        left -= display_width(text)
    return out


def branch_row_cells(branch, mode, name_w, author_w, width, now=None, merged_w=0):
    """One list row as [(text, kind)], kinds mark / name / age / merged /
    author / subject; the texts together are exactly `width` cells. The
    merged column is left out when `merged_w` is 0 (no merge base)."""
    cells = [
        (" ● " if branch.get("current") else "   ", "mark"),
        (_branch_pad(branch.get("name", ""), name_w), "name"),
        ("  " + f"{_branches.age_text(branch_when(branch, mode), now):>4}", "age"),
    ]
    if merged_w:
        cells.append(("  " + _branch_pad(branch_merged_text(branch), merged_w), "merged"))
    if author_w:
        cells.append(("  " + _branch_pad(branch.get("author", ""), author_w), "author"))
    cells.append(("  " + (branch.get("subject") or ""), "subject"))
    return _branch_fit_row(cells, width)


def tag_row_cells(tag, latest_name, name_w, width, now=None):
    """One Tags row as [(text, kind)], kinds mark / name / age / subject;
    `◆` marks the latest tag in the history of HEAD."""
    cells = [
        (" ◆ " if latest_name and tag.get("name") == latest_name else "   ", "mark"),
        (_branch_pad(tag.get("name", ""), name_w), "name"),
        ("  " + f"{_branches.age_text(tag.get('at'), now):>4}", "age"),
        ("  " + (tag.get("subject") or ""), "subject"),
    ]
    return _branch_fit_row(cells, width)


def tag_header(latest):
    """The line above the tag list naming the latest tag in the history of HEAD."""
    if not latest:
        return "No tag in the history of HEAD"
    n = latest.get("distance") or 0
    if not n:
        return f"Latest tag in history: {latest['name']} (at HEAD)"
    return (f"Latest tag in history: {latest['name']} "
            f"({n} commit{'s' if n != 1 else ''} before HEAD)")


def branch_count_text(shown, total, noun="branch"):
    """`12 branches` (or `12 tags`), or `3 of 12` while a filter hides some."""
    if shown == total:
        plural = noun + ("es" if noun.endswith(("s", "sh", "ch", "x")) else "s")
        return f"{total} " + (noun if total == 1 else plural)
    return f"{shown} of {total}"


def branch_footer(tab, width, filtering=False, base_name=None):
    """The footer hint for the open tab, most important parts kept.
    `base_name` (the merge base) adds `p=pull <base>` on Branches."""
    if filtering:
        parts = [("type to filter", 0), ("Enter=done", 1), ("Esc=clear", 2),
                 ("↑/↓=move", 3)]
    elif tab == BRANCH_TAB_TAGS:
        parts = [("s=sort", 1), ("Tab=branches", 2), ("/=filter", 3), ("c=copy", 4),
                 ("Esc=close", 0)]
    else:
        parts = [("Enter=switch", 0), ("m=merge into…", 2), ("d=delete", 3),
                 ("s=sort", 4), ("r=remotes", 5), ("Tab=tags", 6),
                 ("/=filter", 7), ("c=copy", 8), ("Esc=close", 1)]
        if base_name:
            parts.insert(2, (f"p=pull {base_name}", 2.5))
    return fit_hint(parts, width)


def branch_merge_done_text(res):
    """The flash after a merge that worked."""
    how = ""
    if res.get("already"):
        how = " (already up to date)"
    elif res.get("fast_forward"):
        how = " (fast-forward)"
    return (f"Merged {res.get('source')} into {res.get('target')}{how};"
            f" now on {res.get('target')}")


def branch_pull_done_text(res):
    """What a pull that worked says: the new commits, or up to date."""
    name = res.get("branch", "")
    if not res.get("updated"):
        return f"{name} is already up to date"
    n = res.get("commits") or 0
    return f"Pulled {name}: {n} new commit{'s' if n != 1 else ''}" if n else f"Pulled {name}"


def _plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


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
                lines.append(f"{_plural(len(dirty), 'tracked file', 'tracked files')}"
                             " with uncommitted changes.")
            if working:
                lines.append(f"{_plural(working, 'job', 'jobs')} in this folder"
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

    def _branch_pull(self, cwd, base, redraw):
        """`p`: pull the merge base (main, else master), fast-forward only.
        Returns a note for the count line."""
        if not base:
            return "No main or master to pull"
        name = base.get("name", "")
        if name == _branches.current_branch(cwd):
            working = self._branch_working_jobs()
            if working:
                pick = self._choice_dialog(
                    f"Pull {name}?",
                    [f"{name} is checked out and"
                     f" {_plural(working, 'job', 'jobs')} in this folder"
                     f" {'are' if working != 1 else 'is'} working:"
                     " their files change under them."],
                    [("pull", "Pull", ""), ("cancel", "Cancel", "")], default=1)
                if pick != "pull":
                    return ""
        redraw(f"Pulling {name}…")
        res = _branches.pull_branch(cwd, name) or {}
        if res.get("ok"):
            return branch_pull_done_text(res)
        self._show_text_modal(f"Could not pull {name}",
                              [("git", res.get("message") or "git pull failed")])
        return ""

    def _branch_cannot_merge(self, lines):
        self._choice_dialog("Cannot merge", lines, [("ok", "OK", "")])

    def _branch_merge(self, cwd, every, sort, under, redraw):
        """`m`: merge the current branch into a picked local branch, then
        leave that one checked out. Returns True when the repo changed
        branch (the modal then closes), else a note for the count line."""
        current = _branches.current_branch(cwd)
        if not current:
            self._branch_cannot_merge(["Not on a branch (detached HEAD).",
                                       "Check out a branch first."])
            return ""
        dirty = _branches.dirty_files(cwd) or []
        if dirty:
            self._branch_cannot_merge([
                f"{_plural(len(dirty), 'tracked file has', 'tracked files have')}"
                " uncommitted changes.",
                "Commit or discard them first; a merge never stashes."])
            return ""
        targets = [b for b in _branches.sort_branches(every, sort)
                   if not b.get("remote") and b.get("name") != current]
        if not targets:
            return "No other local branch to merge into"
        default = _branches.default_branch(cwd, every)
        start_name = _branches.merge_target_default(current, every, default, cursor=under)
        start = next((b for b in targets if b.get("name") == start_name), None)
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def label(b):
            segs = [(b.get("name", ""), 0)]
            if b.get("name") == default:
                segs.append(("  default", dim))
            return segs

        target = self._fuzzy_pick(
            f"Merge {current} into…", targets, label, lambda b: b.get("name", ""),
            empty_hint="No branch matches", start=start,
            footer=" Type to filter  ↑/↓=move  Enter=merge into this one  Esc=cancel")
        if target is None:
            return ""
        tname = target.get("name", "")
        working = self._branch_working_jobs()
        source = _branches.pull_source(cwd, tname)
        lines = [f"Then {tname} is checked out. Nothing is pushed."]
        if working:
            lines.append(f"{_plural(working, 'job', 'jobs')} in this folder"
                         f" {'are' if working != 1 else 'is'} working:"
                         " their files change under them.")
        choices = [("merge", "Merge", ""), ("cancel", "Cancel", "")]
        if source:
            # Ask whether to bring the target up to date first.
            lines.insert(0, f"Pull {tname} from {source[0]}/{source[1]} first?")
            choices = [("pull", "Pull, then merge",
                        f"Fast-forward {tname} from {source[0]}/{source[1]}, then merge"),
                       ("merge", "Merge without pulling", ""),
                       ("cancel", "Cancel", "")]
        pick = self._choice_dialog(
            f"Merge {current} into {tname}?", lines, choices,
            default=len(choices) - 1 if working else 0,
        )
        if pick not in ("merge", "pull"):
            return ""
        pulled = ""
        if pick == "pull":
            redraw(f"Pulling {tname}…")
            got = _branches.pull_branch(cwd, tname) or {}
            if not got.get("ok"):
                self._show_text_modal(
                    f"Could not pull {tname}",
                    [("git", got.get("message") or "git fetch failed"),
                     ("now", f"Nothing was merged. The repo is on {current}.")])
                return ""
            pulled = branch_pull_done_text(got)
        redraw(f"Merging {current} into {tname}…")
        res = _branches.merge_into(cwd, tname) or {}
        stage = res.get("stage")
        if stage == "done":
            self._branch_cache = (0.0, "")
            self.flash_msg = branch_merge_done_text(res) + (f" ({pulled})" if pulled else "")
            return True
        if stage == "conflict":
            self._branch_cache = (0.0, "")
            self._branch_conflict(cwd, res)
            return True
        self._show_text_modal(
            f"Could not merge {current} into {tname}",
            [("git", res.get("message") or "git merge failed"),
             ("now", f"The repo is on {res.get('source') or current}.")],
        )
        return ""

    def _branch_conflict(self, cwd, res):
        """A merge stopped with conflicts: abort and go back (the default, and
        what Esc does), or leave it for the user to resolve."""
        source, target = res.get("source", ""), res.get("target", "")
        files = res.get("conflicts") or []
        lines = [f"Merging {source} into {target} stopped with conflicts"
                 + (f" in {_plural(len(files), 'file', 'files')}:" if files else ".")]
        lines += [f"  {f}" for f in files[:BRANCH_CONFLICT_FILES]]
        if len(files) > BRANCH_CONFLICT_FILES:
            lines.append(f"  … and {len(files) - BRANCH_CONFLICT_FILES} more")
        pick = self._choice_dialog(
            "Merge conflict", lines,
            [("abort", "Abort", f"Abort the merge and go back to {source}"),
             ("leave", "Leave it",
              f"Resolve the conflicts by hand (now on {target}, merge in progress)")],
            default=0,
        )
        if pick == "leave":
            self.flash_msg = (f"Merge in progress on {target}: resolve the conflicts,"
                              " then commit")
            return
        out = _branches.abort_merge(cwd, source) or {}
        if out.get("ok"):
            self.flash_msg = f"Merge aborted; back on {source}"
            return
        self.flash_msg = "Could not abort the merge: see git status"
        self._show_text_modal("Could not abort the merge",
                              [("git", out.get("message") or "git merge --abort failed")])

    def _branch_delete(self, cwd, branch, redraw):
        """`d`: delete the branch under the cursor. Local branches are
        deleted locally only; remote branches from the remote only. Never
        both at once. Returns a note for the count line."""
        name = branch.get("name", "")
        is_remote = branch.get("remote", False)

        if not is_remote and branch.get("current"):
            return f"Cannot delete {name}: it is checked out"

        if is_remote:
            remote, _, short = name.partition("/")
            if not short:
                return f"Cannot parse remote branch: {name}"
            lines = [
                f"This removes {short} from the remote ({remote}).",
                "Local branches are not affected.",
            ]
            pick = self._choice_dialog(
                f"Delete remote branch {name}?", lines,
                [("delete", "Delete from remote", ""), ("cancel", "Cancel", "")],
                default=1,
            )
            if pick != "delete":
                return ""
            redraw(f"Deleting {name} from {remote}…")
            res = _branches.delete_remote_branch(cwd, remote, short)
            if res.get("ok"):
                return f"Deleted {name} from {remote}"
            self._show_text_modal(
                f"Could not delete {name}",
                [("git", res.get("message") or "git push --delete failed")],
            )
            return ""

        # Local branch
        merged = branch.get("merged")
        unmerged = merged is False
        source = _branches.pull_source(cwd, name)
        lines = ["This only removes the local branch."]
        if source:
            lines.append(f"The remote branch ({source[0]}/{source[1]}) is not affected.")

        if unmerged:
            lines.insert(0, "WARNING: this branch has not been merged."
                         " Deleting it may lose work.")
            pick = self._choice_dialog(
                f"Delete unmerged local branch {name}?", lines,
                [("force", "Delete anyway", "Force-delete the unmerged branch"),
                 ("cancel", "Cancel", "")],
                default=1,
            )
            if pick != "force":
                return ""
            redraw(f"Deleting {name}…")
            res = _branches.delete_local_branch(cwd, name, force=True)
        else:
            pick = self._choice_dialog(
                f"Delete local branch {name}?", lines,
                [("delete", "Delete", ""), ("cancel", "Cancel", "")],
                default=1,
            )
            if pick != "delete":
                return ""
            redraw(f"Deleting {name}…")
            res = _branches.delete_local_branch(cwd, name)
            if not res.get("ok") and res.get("unmerged"):
                pick2 = self._choice_dialog(
                    f"{name} is not fully merged",
                    ["Git says this branch has commits not in its upstream"
                     " or HEAD.", "Deleting it may lose work."],
                    [("force", "Delete anyway", ""), ("cancel", "Cancel", "")],
                    default=1,
                )
                if pick2 != "force":
                    return ""
                redraw(f"Deleting {name}…")
                res = _branches.delete_local_branch(cwd, name, force=True)

        if res.get("ok"):
            note = f"Deleted local branch {name}"
            if source:
                note += f" (remote still exists)"
            return note
        self._show_text_modal(
            f"Could not delete {name}",
            [("git", res.get("message") or "git branch -d failed")],
        )
        return ""

    def _action_branch_modal(self):
        """The branch modal: Branches and Tags tabs over the live dashboard.

        Branches: every branch (●  on the current one) and whether it is
        merged into main (else master; named on the count line), sorted by `s`
        (last opened, date created, alphabetical; dash pref branch_sort),
        remote branches shown with `r` (branch_show_remotes), Enter or a
        double click switches, `m` merges the current branch into a picked
        one (offering to pull it first), `p` pulls main (else master), `d`
        deletes the branch under the cursor (local only or remote only, never
        both; warns when unmerged). Tags: every tag (◆ on the latest in the
        history of HEAD, named in the header), sorted by `s` (branch_tag_sort).
        On both, `/` filters by name and `c` copies the name. Tab / Shift-Tab
        or a click on the switch flip the tab. Esc clears the filter, then
        closes; q closes."""
        cwd = self._project_dir()
        if not _branches.is_repo(cwd):
            self.flash_msg = "Not a git repository"
            return
        prefs = _load_dash_prefs()
        sort, remotes = branch_prefs(prefs)
        tag_sort = branch_tag_pref(prefs)
        tab = BRANCH_TAB_BRANCHES
        filtering, note = False, ""
        # Per tab: cursor, scroll, the name the cursor stays on across a
        # re-sort or re-read, and the filter text.
        st = {t: {"cursor": 0, "scroll": 0, "keep": None, "query": ""} for t in BRANCH_TABS}
        click_mask = (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                      | curses.BUTTON1_DOUBLE_CLICKED)
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        mark_attr = curses.color_pair(C_GREEN) | curses.A_BOLD

        base = None                  # the merge base; read with the list

        def read():
            nonlocal base
            base = _branches.merge_base(cwd)
            return _branches.list_branches(cwd, remotes=remotes) or []

        every = read()
        tags, latest = None, None    # read on the first visit to the Tags tab
        listed, spans, list_h, top = [], [], 1, BRANCH_LIST_TOP
        # The cursor opens on the current branch.
        st[BRANCH_TAB_BRANCHES]["keep"] = next(
            (b.get("name") for b in every if b.get("current")), None)

        def load_tags():
            nonlocal tags, latest
            tags = _branches.list_tags(cwd) or []
            latest = _branches.latest_tag(cwd)
            st[BRANCH_TAB_TAGS].update(cursor=0, scroll=0,
                                       keep=latest.get("name") if latest else None)

        def place(items):
            s = st[tab]
            if s["keep"] is not None:
                names = [i.get("name") for i in items]
                if s["keep"] in names:
                    s["cursor"] = names.index(s["keep"])
            s["cursor"] = max(0, min(s["cursor"], len(items) - 1))
            if s["cursor"] < s["scroll"]:
                s["scroll"] = s["cursor"]
            if s["cursor"] >= s["scroll"] + list_h:
                s["scroll"] = s["cursor"] - list_h + 1
            s["scroll"] = max(0, min(s["scroll"], max(0, len(items) - list_h)))

        def draw(line_note):
            nonlocal listed, spans, list_h, top
            if tab == BRANCH_TAB_TAGS and tags is None:
                load_tags()
            sh, sw = self.scr.getmaxyx()
            h, w, put = self._menu_frame(rows=sh, cols=sw)
            on_tags = tab == BRANCH_TAB_TAGS
            top = BRANCH_TAG_LIST_TOP if on_tags else BRANCH_LIST_TOP
            list_h = max(1, h - top - 2)
            s = st[tab]
            # Title row: " Git", the tab switch, the sort and (Branches) remotes.
            spans = []
            x = 0
            put(0, x, " Git  ", curses.A_BOLD)
            x += 6
            for text, seg_tab, active in branch_tab_segments(tab):
                put(0, x, text, curses.A_REVERSE | curses.A_BOLD if active else 0)
                spans.append((x, x + display_width(text), ("tab", seg_tab)))
                x += display_width(text) + 1
            extras = [(f" sort: {_branches.TAG_SORT_LABELS[tag_sort]}", "sort")] if on_tags \
                else [(f" sort: {_branches.SORT_LABELS[sort]}", "sort"),
                      (f" remotes: {'on' if remotes else 'off'}", "remotes")]
            for text, what in extras:
                put(0, x + 1, text, dim)
                spans.append((x + 1, x + 1 + display_width(text), (what, None)))
                x += 1 + display_width(text)
            put(1, 0, "─" * w, curses.A_DIM)
            put(h - 2, 0, "─" * w, curses.A_DIM)
            put(h - 1, 0, branch_footer(tab, w, filtering,
                                        base.get("name") if base else None), dim)
            if on_tags:
                put(2, 0, " " + tag_header(latest), 0 if latest else dim)
                listed = branch_filter(_branches.sort_tags(tags, tag_sort), s["query"])
                count = branch_count_text(len(listed), len(tags), "tag")
            else:
                listed = branch_filter(_branches.sort_branches(every, sort), s["query"])
                count = (branch_count_text(len(listed), len(every)) + "  ·  "
                         + branch_base_text(base))
            place(listed)
            cy = top - 1
            if filtering or s["query"]:
                head = f" /{s['query']}" + ("▏" if filtering else "")
                put(cy, 0, head, curses.color_pair(C_CYAN) if filtering else 0)
                put(cy, display_width(head) + 2, count, dim)
            else:
                put(cy, 0, " " + count, dim)
            if line_note:
                put(cy, max(0, w - display_width(line_note) - 1), line_note, mark_attr)
            now = time.time()
            if on_tags:
                name_w = branch_columns(listed, w)[0]
                latest_name = latest.get("name") if latest else ""
                rows = [tag_row_cells(t, latest_name, name_w, w, now) for t in
                        listed[s["scroll"]:s["scroll"] + list_h]]
            else:
                name_w, author_w = branch_columns(listed, w)
                merged_w = BRANCH_MERGED_CELLS if base else 0
                rows = [branch_row_cells(b, sort, name_w, author_w, w, now, merged_w)
                        for b in listed[s["scroll"]:s["scroll"] + list_h]]
            for i, cells in enumerate(rows):
                item = listed[s["scroll"] + i]
                is_cur = s["scroll"] + i == s["cursor"]
                bx = 0
                for text, kind in cells:
                    attr = 0
                    if kind == "mark":
                        attr = mark_attr
                    elif kind == "name" and item.get("remote"):
                        attr = dim
                    elif kind == "merged" and item.get("merged"):
                        attr = curses.color_pair(C_GREEN)
                    elif kind in ("age", "merged", "author", "subject"):
                        attr = dim
                    if is_cur:
                        attr = curses.A_REVERSE | (attr & curses.A_BOLD)
                    put(top + i, bx, text, attr)
                    bx += display_width(text)
            if not listed:
                if on_tags:
                    empty = "No tag matches" if s["query"] else "No tags"
                else:
                    empty = "No branch matches" if s["query"] else "No branches"
                put(top, 1, empty, dim)
            self.scr.refresh()

        def cur_item():
            c = st[tab]["cursor"]
            return listed[c] if 0 <= c < len(listed) else None

        def move(to):
            s = st[tab]
            s["cursor"] = max(0, min(to, len(listed) - 1)) if listed else 0
            item = cur_item()
            s["keep"] = item.get("name") if item else None

        while True:
            draw(note)
            ch = self._getch()
            if ch == -1:
                continue
            note = ""
            s = st[tab]
            item = cur_item()
            s["keep"] = item.get("name") if item else None
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "[Z":
                    ch = curses.KEY_BTAB
                elif seq == "":
                    if filtering or s["query"]:
                        s["query"], filtering = "", False
                        continue
                    else:
                        return
                else:
                    decoded = self.decode_escape_key(seq)
                    if decoded is None:
                        continue
                    ch = decoded
            if filtering:
                if ch in (10, 13, curses.KEY_ENTER):
                    filtering = False
                    continue
                if ch in (127, 8, curses.KEY_BACKSPACE):
                    s["query"] = s["query"][:-1]
                    continue
                if 32 <= ch < 127:
                    s["query"] += chr(ch)
                    s.update(cursor=0, scroll=0, keep=None)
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
                    move(s["cursor"] - 3)
                    continue
                if self._is_wheel_down(bstate):
                    move(s["cursor"] + 3)
                    continue
                if not bstate & click_mask:
                    continue
                if my == 0:
                    hit = next((what for x0, x1, what in spans if x0 <= mx < x1), None)
                    if hit and hit[0] == "tab":
                        tab, filtering = hit[1], False
                    elif hit and hit[0] == "sort":
                        ch = ord("s")
                    elif hit and hit[0] == "remotes":
                        ch = ord("r")
                    if ch == curses.KEY_MOUSE:
                        continue
                elif (top <= my < top + list_h
                        and s["scroll"] + my - top < len(listed)):
                    move(s["scroll"] + my - top)
                    if not bstate & curses.BUTTON1_DOUBLE_CLICKED:
                        continue
                    ch = 10
                else:
                    continue
            item = cur_item()        # a click may have moved the cursor
            if ch in (curses.KEY_UP, ord("k")):
                move(s["cursor"] - 1)
            elif ch in (curses.KEY_DOWN, ord("j")):
                move(s["cursor"] + 1)
            elif ch in (4, curses.KEY_SF):
                move(s["cursor"] + JUMP_ROWS)
            elif ch in (21, curses.KEY_SR):
                move(s["cursor"] - JUMP_ROWS)
            elif ch == curses.KEY_PPAGE:
                move(s["cursor"] - list_h)
            elif ch == curses.KEY_NPAGE:
                move(s["cursor"] + list_h)
            elif ch == curses.KEY_HOME:
                move(0)
            elif ch == curses.KEY_END:
                move(len(listed) - 1)
            elif ch == ord("/"):
                filtering = True
            elif ch == ord("c") and item:
                ok = _copy_to_clipboard(item.get("name", ""))
                note = f"Copied {item.get('name')}" if ok else "Could not copy"
            elif ch == ord("s") and tab == BRANCH_TAB_TAGS:
                modes = _branches.TAG_SORT_MODES
                tag_sort = modes[(modes.index(tag_sort) + 1) % len(modes)]
                self._branch_save_pref(BRANCH_PREF_TAG_SORT, tag_sort)
            elif tab != BRANCH_TAB_BRANCHES:
                continue
            elif ch == ord("s"):
                sort = _branches.SORT_MODES[
                    (_branches.SORT_MODES.index(sort) + 1) % len(_branches.SORT_MODES)]
                self._branch_save_pref(BRANCH_PREF_SORT, sort)
            elif ch == ord("r"):
                remotes = not remotes
                self._branch_save_pref(BRANCH_PREF_REMOTES, remotes)
                every = read()
            elif ch == ord("p"):
                note = self._branch_pull(cwd, base, draw)
                every = read()
            elif ch == ord("d") and item:
                note = self._branch_delete(cwd, item, draw)
                every, tags = read(), None
            elif ch == ord("m"):
                done = self._branch_merge(cwd, every, sort, item, draw)
                if done is True:
                    return
                note = done
                every, tags = read(), None
            elif ch in (10, 13, curses.KEY_ENTER) and item:
                done = self._branch_switch(cwd, item, draw)
                if done is True:
                    return
                note = done
