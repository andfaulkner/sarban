# Part of scripts/sb-agents-dash.py: Sarban setup in this folder (the Setup button, its menu entry, _choice_dialog).
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.
#
# Plan: docs/todos/todo-sarban-project-setup.md, Part 6. The data comes from
# scripts/sb-agents-setup.py through the helper (_helper._setup_module()).

# Lines of text in a _choice_dialog are at most this many cells; callers wrap.
CHOICE_DIALOG_TEXT_CELLS = 70

SETUP_MENU_ENTRY = ("Set up Sarban in this folder…", "", "_action_setup", ())
RERUN_MENU_ENTRY = ("Rerun setup…", "", "_action_setup", ())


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
        on a narrow row it is the first to go, Chains and ≡ keep their place."""
        self._setup_span = None
        label = self._setup_label()
        if label is None:
            return None
        sx0 = chains_x0 - 1 - display_width(label)
        if sx0 <= rx + 2:
            return None
        self._safe_addstr(MODELS_Y, sx0, label, self._setup_button_attr())
        self._setup_span = (sx0, sx0 + display_width(label))
        return (sx0, self._setup_span[1], "_action_setup")

    def _setup_button_attr(self):
        """`Setup` in white on blue; `Rerun setup` like ⛓ Chains."""
        if setup_is_done(self._setup_state):
            return curses.color_pair(C_DIM) | curses.A_REVERSE
        return setup_button_attr()

    # ── Menus ──────────────────────────────────────────────────────────

    def _with_setup_entry(self, entries):
        return with_setup_entry(entries, self._setup_state)

    # ── The action ─────────────────────────────────────────────────────

    def _action_setup(self):
        """Set Sarban up in this folder, or run its setup again. A stub until
        step 9 of the plan writes the flow."""
        self.flash_msg = "Setup: coming in the next step"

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
        while True:
            h, w, put = self._menu_frame(
                rows=top + len(choices) + 4, cols=CHOICE_DIALOG_TEXT_CELLS + 6)
            put(0, 1, title, curses.A_BOLD)
            put(1, 0, "─" * w, curses.A_DIM)
            for i, line in enumerate(lines):
                put(2 + i, 1, line)
            row_of = {}
            for i, (_id, label, text) in enumerate(choices):
                y = top + i
                row_of[y] = i
                num = str(i + 1) if i < numbered else " "
                pad = " " * (lw - display_width(label))
                put(y, 1, f" {num}  {label}{pad} ",
                    curses.A_REVERSE if i == sel else 0)
                if text:
                    put(y, lw + 8, text, dim)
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
