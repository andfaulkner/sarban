# Part of scripts/sb-agents-dash.py: Sarban setup in this folder (the Setup buttons,
# the menu entry, _choice_dialog and the setup flow).
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.
#
# Plan: docs/todos/todo-sarban-project-setup.md, Part 6. The data comes from
# scripts/sb-agents-setup.py through the helper (_helper._setup_module()).

# Lines of text in a _choice_dialog are at most this many cells; callers wrap.
CHOICE_DIALOG_TEXT_CELLS = 70

SETUP_MENU_ENTRY = ("Set up Sarban in this folder…", "", "_action_setup", ())
RERUN_MENU_ENTRY = ("Rerun setup…", "", "_action_setup", ())

# The block in the empty job area of a folder that is not set up.
SETUP_CTA_HEAD = "Sarban is not set up in this folder."
SETUP_CTA_HINT = "Enter or click"
SETUP_CTA_TEXT = (
    "Setup adds Sarban's tools for Claude Code here: for one repo, or for a",
    "workspace of several repos. It is optional: n starts a job without it.",
)
# Filters that can empty the job list; with one on, the block is not shown.
SETUP_CTA_FILTERS = ("only_chains", "only_groups", "only_queues")

SETUP_TYPE_NAMES = {"single": "single-repo", "polyrepo": "polyrepo workspace"}
SETUP_CODEBASE_TEXT = (
    "A polyrepo workspace clones other repos into repos/ here and writes",
    "CLAUDE.md and .claude/ files beside your code.",
)


def _isatty(fd):
    try:
        return os.isatty(fd)
    except OSError:
        return False


def _run_setup_program(argv, cwd):
    """Run `argv` in `cwd` on the terminal and return its exit status.
    Ctrl-C goes to the whole foreground group: the program handles it (the
    setup scripts clean up and exit 130) while the dashboard only waits, so
    it is never killed half way. A Python handler, not SIG_IGN, so the child
    starts with the default (an ignored signal would stay ignored in it).
    127 when the program cannot be started."""
    try:
        old = signal.signal(signal.SIGINT, lambda *_: None)
    except ValueError:  # not the main thread
        old = None
    # The setup scripts ask their questions on stderr: when the dashboard's
    # stderr goes to a file, send the program's to the terminal instead.
    stderr = 1 if not _isatty(2) and _isatty(1) else None
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stderr=stderr)
        return proc.wait()
    except OSError:
        return 127
    finally:
        if old is not None:
            signal.signal(signal.SIGINT, old)


def setup_is_done(state):
    """True when `state` (sb-agents-setup.state()) says the folder is set up."""
    return bool(state) and state.get("status") == "done"


def with_setup_entry(entries, state):
    """`entries` of the ≡ / empty-space menu with the setup entry added: first
    when the folder is not set up, just above Settings when it is. Unchanged
    when the state is unknown (None)."""
    if not state:
        return list(entries)
    if not setup_is_done(state):
        return [SETUP_MENU_ENTRY, *entries]
    at = next(
        (i for i, e in enumerate(entries) if e[2] == "_action_settings"),
        len(entries),
    )
    return [*entries[:at], RERUN_MENU_ENTRY, *entries[at:]]


class DashSetupMixin:
    SETUP_LABEL = " Setup "
    RERUN_LABEL = " Rerun setup "
    _setup_state = None  # sb-agents-setup.state() for the project folder
    _setup_span = None  # Setup / Rerun setup button, left of ⛓ Chains
    _setup_cta_span = None  # (y, x0, x1) of the empty job area's button

    # ── State ──────────────────────────────────────────────────────────

    def _setup_refresh(self):
        """Read the setup state of the folder this dashboard runs in. Called
        at start and after a setup run, never from draw: it walks the disk."""
        try:
            self._setup_state = _helper._setup_module().state(
                os.getcwd(), Path.home())
        except (OSError, ValueError, AttributeError):
            self._setup_state = None
        return self._setup_state

    def _setup_label(self):
        """The button's label for the current state, None when unknown."""
        state = self._setup_state
        if not state:
            return None
        return self.RERUN_LABEL if setup_is_done(state) else self.SETUP_LABEL

    def _setup_tooltip(self):
        if setup_is_done(self._setup_state):
            return "Run setup again in this folder — Enter to see what it does"
        return "Set up Sarban in this folder — Enter to choose how"

    # ── Models row button ──────────────────────────────────────────────

    def _draw_setup_button(self, chains_x0, rx):
        """Draw the button one blank cell left of ⛓ Chains (which starts at
        `chains_x0`) when it still starts right of `rx + 2`, the end of the
        row's other items. Returns its topbar entry, or None when not drawn:
        on a narrow row it is the first to go, Chains and ≡ keep their place.
        When the folder is already set up, the button is not shown — rerun is
        in the ≡ menu only."""
        self._setup_span = None
        label = self._setup_button_label()
        if label is None:
            return None
        sx0 = chains_x0 - 1 - display_width(label)
        if sx0 <= rx + 2:
            return None
        self._safe_addstr(MODELS_Y, sx0, label, self._setup_button_attr())
        self._setup_span = (sx0, sx0 + display_width(label))
        return (sx0, self._setup_span[1], "_action_setup")

    def _setup_button_label(self):
        """The label the Models row button would show, None when the
        button is not wanted (state unknown, or the folder is set up)."""
        if setup_is_done(self._setup_state):
            return None
        return self._setup_label()

    def _setup_button_attr(self):
        """`Setup` in white on blue; `Rerun setup` like ⛓ Chains."""
        if setup_is_done(self._setup_state):
            return curses.color_pair(C_DIM) | curses.A_REVERSE
        return setup_button_attr()

    # ── Menus ──────────────────────────────────────────────────────────

    def _with_setup_entry(self, entries):
        return with_setup_entry(entries, self._setup_state)

    # ── Empty job area ─────────────────────────────────────────────────

    def _setup_cta_visible(self):
        """True when the Jobs tab shows the setup block in its empty job
        area: the folder is not set up, there are no rows, no search or
        filter narrows the list, and the zombie view is off."""
        state = self._setup_state
        if not state or setup_is_done(state):
            return False
        if getattr(self, "tab", TAB_JOBS) != TAB_JOBS:
            return False
        if getattr(self, "zombie_mode", False) or self.rows:
            return False
        if getattr(self, "search", "") or getattr(self, "searching", False):
            return False
        return not any(getattr(self, flag, False) for flag in SETUP_CTA_FILTERS)

    def _setup_cta_focused(self):
        """The block's button holds the focus while nothing else does."""
        if (getattr(self, "_tab_focus", None) is not None
                or getattr(self, "_topbar_focus", None) is not None
                or getattr(self, "_view_focus", None) is not None):
            return False
        return not any(getattr(self, flag, False)
                       for flag, *_ in Dashboard.TABS_ROW_BUTTONS)

    def _draw_setup_cta(self, top, bottom):
        """Draw the setup block in rows top..bottom-1 of the empty job area.
        Sets `_setup_cta_span` to (y, x0, x1) of the button. With fewer than
        three free rows only the button line is drawn."""
        self._setup_cta_span = None
        free = bottom - top
        if free <= 0:
            return
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        if free < 3:
            button_y, lines = top, ()
        else:
            button_y = top + 3
            lines = ((top + 1, SETUP_CTA_HEAD, 0),) + tuple(
                (button_y + 2 + i, text, dim) for i, text in enumerate(SETUP_CTA_TEXT))
        for y, text, attr in lines:
            if y < bottom:
                self._safe_addstr(y, 2, text, attr)
        x0 = 3
        x1 = x0 + display_width(self.SETUP_LABEL)
        attr = setup_button_attr()
        if self._setup_cta_focused():
            focus = curses.color_pair(C_CYAN) | curses.A_BOLD
            self._safe_addstr(button_y, x0 - 1, BUTTON_FOCUS_MARKS[0], focus)
            self._safe_addstr(button_y, x1, BUTTON_FOCUS_MARKS[1], focus)
        self._safe_addstr(button_y, x0, self.SETUP_LABEL, attr)
        self._safe_addstr(button_y, x1 + 3, SETUP_CTA_HINT, dim)
        self._setup_cta_span = (button_y, x0, x1)

    def _setup_cta_key(self, ch):
        """Enter on the Jobs tab runs setup when the block shows and nothing
        else has the focus. True when the key was used."""
        if ch not in (10, 13, curses.KEY_ENTER):
            return False
        if not (self._setup_cta_visible() and self._setup_cta_focused()):
            return False
        self._action_setup()
        return True

    def _setup_cta_click(self, mx, my):
        """A left click on the block's button runs setup. True when used."""
        span = getattr(self, "_setup_cta_span", None)
        if not span or my != span[0] or not span[1] <= mx < span[2]:
            return False
        if not self._setup_cta_visible():
            return False
        self._action_setup()
        return True

    # ── The action ─────────────────────────────────────────────────────

    def _action_setup(self):
        """Set Sarban up in this folder, or run its setup again: ask what to
        do (_setup_plan), run the setup program on the terminal (_setup_run),
        then read the state again (_setup_after). Every box's Cancel, Back,
        Esc and q leave the folder untouched."""
        state = self._setup_refresh()
        if not state:
            self.flash_msg = "Setup: could not read this folder's setup state"
            return
        plan = self._setup_plan(state)
        if plan is None:
            self.flash_msg = "Setup not run"
            return
        run_state, setup_type, confirmed = plan
        refused = _helper._setup_module().root_refused(run_state["root"], Path.home())
        if refused and run_state["kind"] != "checkout":
            self.flash_msg = f"Setup not run: {run_state['root']} cannot be set up ({refused})"
            return
        argv = _helper._setup_module().setup_argv(
            _helper.WORKSPACE, run_state, setup_type, confirmed_codebase=confirmed)
        rc = self._setup_run(argv, run_state["root"])
        self._setup_after(rc, setup_type)

    def _setup_plan(self, state):
        """Ask what to run. Returns (state to run with, type, confirmed
        codebase), or None when the user cancelled."""
        setup = _helper._setup_module()
        if state["kind"] == "checkout":
            pick = self._choice_dialog(
                "Run ./sb setup in this Sarban checkout?",
                setup.rerun_lines(state, Path.home()),
                [("cancel", "Cancel", "leave everything as it is"),
                 ("run", "Run ./sb setup", "settings, repos and context files")],
                default=0)
            return (state, None, False) if pick == "run" else None
        if setup_is_done(state):
            setup_type = state.get("type")
            pick = self._choice_dialog(
                f"Rerun the {SETUP_TYPE_NAMES.get(setup_type, setup_type)} setup?",
                setup.rerun_lines(state, Path.home()),
                [("cancel", "Cancel", "leave everything as it is"),
                 ("run", "Rerun setup", "go through the steps again")],
                default=0)
            return (state, setup_type, False) if pick == "run" else None
        cwd = os.getcwd()
        last = 0
        while True:
            setup_type = self._setup_pick_type(state, default=last)
            if setup_type is None:
                return None
            if setup_type == "single":
                return (state, "single", False)
            last = 1
            root = str(setup.new_root(cwd, "polyrepo"))
            run_state = dict(state, root=root)
            signs = setup.codebase_signs(cwd)
            if not signs:
                return (run_state, "polyrepo", False)
            if self._setup_codebase_box(signs) == "go":
                return (run_state, "polyrepo", True)

    def _setup_pick_type(self, state, default=0):
        """The type picker: 'single' or 'polyrepo', None on Esc / q."""
        name = Path(state["root"]).name or state["root"]
        return self._choice_dialog(
            f"Set up Sarban in {name}",
            ["Setup is optional. The dashboard works without it."],
            [("single", "Single repo",
              "this folder is one codebase; adds the tools on top of it"),
             ("polyrepo", "Polyrepo workspace",
              "this folder will hold several repos under repos/, with a map "
              "of how they connect")],
            default=default)

    def _setup_codebase_box(self, signs):
        """The warning before a polyrepo setup in a folder that looks like
        one codebase: 'go', or 'back' / None to return to the picker."""
        lines = [f"  {sign}" for sign in signs] + ["", *SETUP_CODEBASE_TEXT]
        return self._choice_dialog(
            "This folder looks like one codebase", lines,
            [("back", "Back", "choose again"),
             ("go", "Make it a polyrepo workspace anyway", "")],
            default=0)

    def _setup_run(self, argv, root):
        """Run the setup program on the terminal and wait for it. In the side
        panel host with a job open, the dashboard's pane is zoomed for the
        run (the selectors need the width) and put back after. Ctrl-C goes to
        the setup program, which stops; the dashboard waits for it to end.
        Returns its exit status (130 when stopped, 127 when it could not run)."""
        restore = self._setup_zoom_in()
        rc = None
        try:
            with self._terminal_released():
                print(f"\nSarban setup in {root}\n  {shlex.join(argv)}\n"
                      "Ctrl-C stops it.\n", flush=True)
                rc = _run_setup_program(argv, root)
                if rc == 127:
                    print("\nCould not start the setup program.", flush=True)
                elif rc:
                    print(f"\nSetup ended with exit status {rc}.", flush=True)
                print("\nPress Enter to return to the dashboard", flush=True)
                with contextlib.suppress(EOFError, KeyboardInterrupt, OSError):
                    input()
        finally:
            if restore:
                self._setup_zoom_out(restore)
        with contextlib.suppress(curses.error):
            curses.flushinp()
        return rc

    def _setup_zoom_in(self):
        """Show the dashboard's own pane alone while a job is open beside it.
        Returns the view to put back after the run: "split" (the two panes
        side by side) or "panel" (the window was zoomed on the job's pane,
        which tmux only allows when keys reached the dashboard while it was
        hidden); None when nothing changed (no panel, or the dashboard's pane
        is already the one zoomed, as in a window too narrow to split)."""
        if not (getattr(self, "panel_hosted", False) and getattr(self, "panel_job", None)):
            return None
        st = _panel.state()
        if st is None or not st.panel_pane:
            return None
        if st.zoomed and st.dash_active:
            return None
        restore = "panel" if st.zoomed else "split"
        _panel.focus("dash")  # leaves a zoom on the job's pane
        return restore if _panel.zoom_active() else None

    def _setup_zoom_out(self, restore):
        """Put back the view `_setup_zoom_in` changed, only while its zoom is
        still there: a user who changed the layout during the run (un-zoomed,
        or zoomed the job) keeps what they chose."""
        self._panel_dirty = True
        st = _panel.state()
        if st is None or not st.panel_pane or not (st.zoomed and st.dash_active):
            return
        _panel.zoom("off")
        if restore == "panel":
            _panel.zoom("on")

    def _setup_after(self, rc, setup_type):
        """After a run: drop the settings cache, read the state again,
        reload the jobs and say how it went."""
        with contextlib.suppress(AttributeError):
            _helper.drop_settings_cache()
        state = self._setup_refresh()
        self.reload()
        if rc == 0 and setup_is_done(state):
            done_type = (state or {}).get("type") or setup_type or "./sb setup"
            self.flash_msg = f"Setup finished: {done_type}"
        else:
            self.flash_msg = f"Setup did not finish (exit {rc})"

    # ── Choice dialog ──────────────────────────────────────────────────

    def _choice_dialog(self, title, lines, choices, default=0):
        """Modal box: a bold `title`, `lines` of text (at most
        CHOICE_DIALOG_TEXT_CELLS cells each; the caller wraps), then
        `choices`, a list of (id, label, text), with the cursor on `default`.
        ↑/↓ (j/k) move, Enter picks, 1-9 pick by number, a click picks.
        Returns the id picked, or None on Esc or q."""
        if not choices:
            return None
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        lines = [fit_cells(line, CHOICE_DIALOG_TEXT_CELLS) for line in lines]
        lw = max(display_width(c[1]) for c in choices)
        top = 2 + len(lines) + (1 if lines else 0)
        sel = min(max(default, 0), len(choices) - 1)
        numbered = min(len(choices), 9)
        cols = CHOICE_DIALOG_TEXT_CELLS + 6
        # A choice's text wraps under itself rather than being cut at the
        # box edge. The inner width follows _menu_frame's own sizing.
        text_x = lw + 8
        try:
            sw = self.scr.getmaxyx()[1]
        except (curses.error, AttributeError, TypeError):
            sw = cols + 4
        text_w = max(10, max(24, min(sw - 4, cols)) - 2 - text_x)
        wrapped = [textwrap.wrap(c[2], text_w) if c[2] else [] for c in choices]
        heights = [max(1, len(parts)) for parts in wrapped]
        while True:
            h, w, put = self._menu_frame(rows=top + sum(heights) + 4, cols=cols)
            put(0, 1, title, curses.A_BOLD)
            put(1, 0, "─" * w, curses.A_DIM)
            for i, line in enumerate(lines):
                put(2 + i, 1, line)
            row_of = {}
            y = top
            for i, (_id, label, _text) in enumerate(choices):
                for k in range(heights[i]):
                    row_of[y + k] = i
                num = str(i + 1) if i < numbered else " "
                pad = " " * (lw - display_width(label))
                put(y, 1, f" {num}  {label}{pad} ",
                    curses.A_REVERSE if i == sel else 0)
                for k, part in enumerate(wrapped[i]):
                    put(y + k, text_x, part, dim)
                y += heights[i]
            put(h - 1, 0, f" ↑/↓=move  Enter=select  1-{numbered}=pick  "
                          "Esc/q=cancel", dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _mid, _mx, my, _mz, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    return choices[row_of[my]][0]
            elif (nav := menu_nav(ch, sel, len(choices), len(choices), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                return choices[sel][0]
            elif ord("1") <= ch <= ord("0") + numbered:
                return choices[ch - ord("1")][0]
            elif ch == ord("q"):
                return None
