# Part of scripts/sb-agents-dash.py: class defaults, __init__, terminal modes, pins writers.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashInitMixin:
    # Exit code that signals the bash wrapper to run the resume command.
    EXIT_HANDOFF = 42

    groups = ()
    jira_links = {}
    jira_card_links = {}
    jira_keys_by_job = {}
    jira_keys_by_pr = {}
    expanded_groups = frozenset()
    collapsed_pr_groups = frozenset()
    collapsed_sections = frozenset()
    group_picker_sort = "created"
    action_menu_sort = "menu"
    pinned_group_modes = ()
    pinned_sort_modes = ()
    pinned_jira_sort_modes = ()
    _claude_model_span = None
    _effort_span = None
    _job_mode_span = None  # mode: <mode> chip on the Models row
    job_mode = ""          # mode new Claude jobs start in ("" = no flag)
    _devin_model_span = None
    _topbar_items = ()
    # Row of each _topbar_items entry (Devin may sit on MODELS_Y + 1), and
    # how far that Devin row pushes the rows under the Models row (0 or 1).
    _topbar_rows = ()
    _models_extra = 0
    _editor_backdrop = None
    _topbar_focus = None
    _view_items = ()
    _view_focus = None
    _tab_focus = None
    _tab_spans = None
    # Settings cog (between the awake button and the clock on TABS_TOP_Y).
    _cog_span = None
    _cog_focus = False
    # Keep-awake button (left of the clock): span, arrow-key focus, cached
    # status, and the first-run check / install threads' results.
    _awake_span = None
    _restart_span = None
    _stale_code_cache = (0.0, ())
    MENU_LABEL = " ≡ "
    _menu_span = None  # ≡ button, right end of the Models row
    prioritize = True
    CHAINS_LABEL = " ⛓ Chains "
    _chains_span = None  # chain launcher button, left of ≡ on the Models row
    _ram_span = None  # RAM button on the tabs row; click / Enter opens the memory modal
    FLAT_ON_LABEL = " ≣ flat "
    FLAT_OFF_LABEL = " ≣ grouped "
    flat_view = False
    _flat_span = None  # kept for compat; always None now (moved to view block)
    _ram_focus = False
    _awake_focus = False
    # Folder name in the title row (project scope): click / Enter shows its path.
    _scope_span = None
    _scope_focus = False
    _branch_span = None
    _branch_focus = False
    _branch_cache = (0.0, "")
    _tooltip = None  # (text, y, x0, x1) of the open tooltip modal
    _tooltip_sticky = False  # when True, tooltip stays visible across navigation
    _cursor_y = None  # screen row of the selected table row, set by draw
    _awake_cache = None
    _awake_first = None
    _awake_install = None
    _esc_pending = None
    _sgr_pending = ()
    _sgr_last_click = (0.0, -1, -1)
    tab = TAB_JOBS
    prs_fetched_at = None

    mem_map = {}  # replaced, never mutated
    activity_map = {}  # replaced, never mutated
    _cpu_sample = None
    _ts_cache = None
    _last_activity_poll = None  # set by _start_mem_map
    sidecar = {}
    prs = {}
    _mem_map_thread = None
    _mem_map_result = None
    _mem_map_rerun = False

    pr_link_scan = {}  # replaced, never mutated
    pr_links_by_job = {}
    pr_links_by_pr = {}
    pr_by_url = {}  # url → PR dict (CI / review state), rebuilt with self.prs
    pr_abbrevs = {}
    pr_link_sources = {}
    pr_link_min = "any"
    abbrev_overrides = {}
    _pr_links_persisted = None
    expanded_prs = frozenset()
    expanded_job_prs = frozenset()
    jira = None
    jira_cursor = 0
    jira_scroll = 0
    jira_groups = ()
    jira_rows = ()
    jira_key_w = 8
    jira_expanded = frozenset()
    _jira_rich_warned = frozenset()
    _jira_render_memo = None
    jira_ghosts_session = frozenset()
    jira_ghost_ttl = _jira.JIRA_GHOST_TTL_MINS
    jira_done_days = _jira.JIRA_DONE_DAYS
    jira_sort = "rank"
    jira_stale_days = _jira.JIRA_STALE_DAYS
    jira_card_lines = 1
    jira_hide_empty = True
    group_clustering = True
    flat_view = False
    only_chains = False
    only_groups = False
    only_queues = False
    order = ()
    name_display = "name"
    jira_notify = True
    jira_sprint_join = True
    _jira_notified = None
    _jira_sprint_join_session = None
    _jira_sprint_notes = None
    _jira_notifier = None
    jira_preset = ""
    _jira_sort_span = None
    jira_board = None
    jira_hits = ()
    _jira_thread = None
    _jira_result = None
    _jira_announce = False
    _jira_shown = False
    jira_error = ""
    _jira_sync_started_mono = None
    jira_synced_mono = None
    docker_snapshot = None
    docker_error = ""
    docker_sort = "name"
    docker_sort_desc = False
    docker_pins = frozenset()
    docker_fetched_mono = None
    _docker_thread = None
    _docker_result = None
    _docker_announce = False
    _docker_dev_ports = None
    _docker_prev_serving = None
    _docker_last_probe_mono = None
    _docker_pending = {}  # replaced, never mutated
    _docker_queued_actions = ()
    _docker_sort_span = None
    _docker_header_spans = ()
    _pr_scan_thread = None
    _pr_scan_result = None
    _pr_scan_rerun = False
    # Fallback for Dashboard subclasses/fixtures built without reload() -
    # keeps _rebuild_rows and _job_tier working before active.json is read.
    active = ()
    active_set = frozenset()
    pr_active = ()
    # Side panel state (docs/todos/todo-agents-job-panel.md). Class defaults
    # so fixtures built with __new__ behave as outside the host.
    panel_hosted = False      # running in the tmux host's dashboard pane
    panel_job = None          # id (or devin:latest… token) open in the panel
    panel_pane = None         # its tmux pane id
    panel_active = False      # the job pane is the active one
    panel_zoomed = False      # the window is zoomed (one pane shown)
    open_mode = OPEN_MODE_PANEL
    panel_shift_tab = False
    _panel_dirty = False      # a focus report / resize asked for a re-query
    _panel_last_poll = 0.0
    _panel_width_due = None   # monotonic time the moved divider is saved
    _panel_cols = 0           # last seen panel width, and the window's
    _panel_window_cols = 0
    _panel_auto_zoomed = False  # zoomed by us because the window is narrow
    _panel_title = ""
    _panel_title_reload = None
    _panel_devin_before = frozenset()
    _panel_open_pending = ""  # --open <id>, opened after the first draw
    _sticky_y = None          # screen line of the sticky open-job line

    def __init__(self, stdscr, paths, resume_file=None, select_id="",
                 tab=TAB_JOBS, open_id=""):
        self.scr = stdscr
        self.tab = TAB_JOBS
        self._tab_state = {}
        self.prs = {k: [] for k in PR_KINDS}
        self.pr_pinned = []
        self.pr_current = []
        self.pr_active = []
        self.prs_fetched_at = None
        self.prs_error = ""
        self.prs_slack_error = ""
        self.prs_data_at = ""
        self._prs_thread = None
        self._prs_result = None
        self._prs_announce = False
        cached = load_prs_cache()
        if cached:
            self.prs, self.prs_data_at = cached
        self.pr_by_url = pr_lookup_by_url(self.prs)
        self._prs_cache_loaded = True
        self.pr_link_scan = load_pr_links_cache()
        self.abbrev_overrides = load_repo_abbrev_overrides()
        stored_min = _load_dash_prefs().get("pr_link_min_confidence")
        self.pr_link_min = (
            stored_min if stored_min in PR_LINK_MIN_CHOICES else "any"
        )
        self.expanded_prs = _load_expanded_prs()
        self.expanded_job_prs = _load_expanded_job_prs()
        self.jobs_dir = paths[0]
        self.pr_pinned, self.pr_current, self.pr_active = read_pr_pins(self.jobs_dir)
        self.sidecar_path = paths[1]
        self.archive_dir = paths[2]
        self.archive_log = paths[3]
        self.resume_file = resume_file

        sort_key, group_mode = _load_view_mode()
        self.sort_idx = SORT_MODES.index(sort_key)
        self.group_idx = GROUP_MODES.index(group_mode)
        self.pinned_group_modes = _load_pinned_group_modes()
        self.pinned_sort_modes = _load_pinned_sort_modes()
        self.group_clustering = _load_group_clustering()
        self.prioritize = _load_prioritize()
        self.flat_view = _load_flat_view()
        self.action_menu_sort = _load_action_menu_sort()
        self.open_new_jobs = _load_open_new_jobs()
        self.job_mode = _load_job_mode()
        set_devin_off(_load_devin_off())
        self.stuck_auto_stop = _load_stuck_auto()
        self.name_display = _load_name_display()
        self.job_scope = _load_job_scope()
        self.hide_done = _load_hide_done()
        self.only_chains = _load_only_chains()
        self.only_groups = _load_only_groups()
        self.only_queues = _load_only_queues()
        self.project_dir = os.getcwd()
        self.cursor = 0
        self.scroll = 0
        self.search = ""
        self.searching = False
        self.selected = set()
        self.expanded_chains = _load_expanded_chains()
        self.expanded_groups = _load_expanded_groups()
        self.collapsed_pr_groups = _load_collapsed_pr_groups()
        self.collapsed_sections = _load_collapsed_sections()
        self.collapsed_queues = _load_collapsed_queues()
        self.queue_names = _load_queue_names()
        self.groups = []
        self.order = []
        self.flash_msg = ""
        self._pending_launches = []
        self.rows = []
        self.total_jobs = 0
        self.handoff_exit = False
        self.zombie_mode = False  # z: showing the zombie sub-view
        self.hidden_columns = set(_load_dash_prefs().get("hidden_columns", []))
        self.show_full_name = False  # w: wrap the cursor row's full name
        self.expanded_names = set()  # row ids whose name was expanded by click
        self.last_reload = time.monotonic()  # restamped by reload()

        self._paste_buf = None  # set by _drain_paste when bracketed paste arrives

        _init_colors()
        curses.curs_set(0)
        # Overlays (Dashboard._write_overlays) go to fd 1 only on a terminal.
        self._overlay_tty = os.isatty(1)
        self.scr.keypad(True)
        self.scr.timeout(100)
        self._enable_mouse()
        _disable_tty_extensions()
        self._enable_bracketed_paste()
        self._init_panel(open_id)
        self._start_awake_first_run()

        self._init_jira()
        self.docker_pins = frozenset(_docker.load_docker_pins())
        self._docker_dev_ports = {}
        self._docker_prev_serving = {}
        self._setup_refresh()  # read once here and after a setup run, never in draw
        self._ts_cache = _helper.load_live_cache()
        self._live_cache_path = _helper.live_cache_path()
        self.reload(force_devin=select_id.startswith(DEVIN_LATEST))
        self._undo_load()
        self._await_live_map()
        self._turn_hook_startup()
        self._sidekick_startup()
        if select_id:
            self._select_by_id(select_id)
        if tab in (TAB_PRS, TAB_JIRA, TAB_DOCKER):
            self._switch_tab(tab)

    def _init_jira(self):
        prefs = _load_dash_prefs()
        self.jira_ghost_ttl = _jira.jira_ghost_ttl_mins(prefs)
        self.jira_done_days = _jira.jira_done_days(prefs)
        self.jira_sort = _jira.jira_sort_mode(prefs)
        self.jira_stale_days = _jira.jira_stale_days(prefs)
        self.jira_card_lines = _jira.jira_card_lines_pref(prefs)
        self.jira_hide_empty = _jira.jira_hide_empty(prefs)
        self.jira_notify = _jira.jira_notify_enabled(prefs)
        self.jira_sprint_join = _jira.jira_sprint_join(prefs)
        self.pinned_jira_sort_modes = _load_pinned_jira_sort_modes(prefs)
        self._jira_notified = {}
        self._jira_sprint_join_session = None
        self._jira_notifier = None
        preset = prefs.get("jira_filters")
        self.jira_preset = preset if isinstance(preset, str) else ""
        if self.jira_preset and TAB_JIRA not in self._tab_state:
            self._tab_state[TAB_JIRA] = (0, 0, set(), self.jira_preset, (None, 0))
        email, token = _jira.jira_credentials(_helper.env_value)
        client = (
            _jira.JiraClient(_jira.jira_base_url(_env_value), email, token)
            if email and token else None
        )
        self.jira = _jira.JiraState(
            cache=_jira.load_jira_cache(),
            columns=_jira.load_columns_config(),
            hidden=prefs.get("jira_hidden_columns", []),
            collapsed=_jira.jira_collapsed_pref(prefs),
            pins=_jira.load_jira_pins(self.jobs_dir),
            client=client,
            groups=_jira.load_jira_groups(self.jobs_dir),
        )
        self.jira_cursor, self.jira_scroll = 0, 0
        self.jira_expanded, self.jira_ghosts_session = set(), set()
        self._jira_rich_warned = set()
        self._jira_render_memo = {}
        self.jira_error = _jira.error_status_text(
            self.jira.cache.get("error"), time.time()
        )

    def _enable_mouse(self):
        """Turn on click + wheel reporting (re-run after curses suspends)."""
        try:
            # REPORT_MOUSE_POSITION is required on mouse-v1 curses builds
            # (macOS python3): they have no BUTTON5 bit, and wheel-down
            # arrives as a bare position event that ALL_MOUSE_EVENTS masks out.
            curses.mousemask(
                curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION
            )
        except curses.error:
            pass
        sys.stdout.write("\x1b[?1006h")
        sys.stdout.flush()

    def _disable_mouse(self):
        """
        Turn mouse reporting off so the terminal's own drag-select (and
        its copy) works again - used while the prompt editor is open.
        """
        try:
            curses.mousemask(0)
        except curses.error:
            pass
        sys.stdout.write("\x1b[?1006l")
        sys.stdout.flush()

    @staticmethod
    def _alt_scroll_terminal(env=None):
        """True in a terminal that knows alternate scroll mode (DECSET 1007)
        and has it off until asked: iTerm2 and xterm. Most others already
        type ↑/↓ for the wheel on the alternate screen, and some of those
        would stay switched off after a 1007l, so they are left alone. Not
        inside tmux, which drops the sequence."""
        env = os.environ if env is None else env
        if env.get("TMUX"):
            return False
        return bool(
            env.get("LC_TERMINAL") == "iTerm2"
            or env.get("TERM_PROGRAM") == "iTerm.app"
            or env.get("ITERM_SESSION_ID")
            or env.get("XTERM_VERSION")
        )

    def _wheel_keys(self, on):
        """Make the wheel type ↑/↓ while a view has the mouse off (the ?
        help, where a drag must select text), and stop again on close.
        In the panel host tmux owns the wheel, so a pane option tells its
        wheel bindings to do it; in a plain terminal alternate scroll mode
        does. Either way the view just sees arrow keys."""
        if getattr(self, "panel_hosted", False):
            _panel.set_wheel_keys(on)
        elif sys.stdout.isatty() and Dashboard._alt_scroll_terminal():
            sys.stdout.write("\x1b[?1007h" if on else "\x1b[?1007l")
            sys.stdout.flush()

    def _enable_bracketed_paste(self):
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()

    def _disable_bracketed_paste(self):
        sys.stdout.write("\x1b[?2004l")
        sys.stdout.flush()

    def _enable_focus_reports(self):
        """Ask for ESC[I / ESC[O focus reports: inside the host they say the
        other pane (or the terminal window) took or gave back the focus."""
        if getattr(self, "panel_hosted", False):
            sys.stdout.write("\x1b[?1004h")
            sys.stdout.flush()

    def _disable_focus_reports(self):
        if getattr(self, "panel_hosted", False):
            sys.stdout.write("\x1b[?1004l")
            sys.stdout.flush()

    def _push_kitty_keys(self):
        # iTerm2 ≥3.5 (and kitty/ghostty/wezterm) only tell Shift-Enter apart
        # from Enter under the kitty keyboard protocol; flag 1 keeps plain
        # text, Enter, Tab and arrows in their legacy encodings.
        sys.stdout.write("\x1b[>1u")
        sys.stdout.flush()

    def _pop_kitty_keys(self):
        sys.stdout.write("\x1b[<u")
        sys.stdout.flush()

    def _drain_paste(self):
        """Read remaining bracketed-paste content until ESC[201~.

        Called when _read_escape_seq got [200~ and some content but
        the end marker wasn't in the nodelay burst. Appends to the
        partial content already in self._paste_buf.
        """
        buf = []
        cap = 100_000
        _raw = self.scr.getch
        while len(buf) < cap:
            byte = _raw()
            if byte == -1:
                continue
            if byte == 27:
                trail = ""
                self.scr.nodelay(True)
                try:
                    while True:
                        nxt = _raw()
                        if nxt == -1:
                            break
                        trail += chr(nxt) if 0 <= nxt <= 255 else ""
                finally:
                    self.scr.nodelay(False)
                    self.scr.timeout(100)
                if trail == "[201~":
                    break
                buf.append("\x1b" + trail)
                continue
            if 0 <= byte <= 255:
                buf.append(chr(byte))
        # Decode once the whole paste is in hand: a multi-byte character
        # can straddle the first burst and this drain.
        self._paste_buf = _latin1_to_utf8(self._paste_buf + "".join(buf))

    def _read_current(self):
        """Read current.json from the jobs directory."""
        return read_current(self.jobs_dir)

    def _read_active(self):
        """Read active.json from the jobs directory."""
        return read_active(self.jobs_dir)

    def _write_order(self, ids):
        Dashboard._undo_touch(self)
        known = {j["_id"] for j in self.jobs}
        ids = [i for i in ids if i in known and not is_pending_id(i)]
        try:
            with open(self.jobs_dir / "order.json", "w") as f:
                json.dump(ids, f)
        except OSError as exc:
            self.flash_msg = f"Could not write order.json: {exc}"
            return False
        self.order = ids
        return True

    def _write_pins(self, ids):
        """Write pins.json to the jobs directory."""
        Dashboard._undo_touch(self)
        with open(self.jobs_dir / "pins.json", "w") as f:
            json.dump(ids, f)

    def _write_current(self, ids):
        """Write current.json to the jobs directory."""
        Dashboard._undo_touch(self)
        with open(self.jobs_dir / "current.json", "w") as f:
            json.dump(ids, f)

    def _write_active(self, ids):
        """Write active.json to the jobs directory."""
        Dashboard._undo_touch(self)
        with open(self.jobs_dir / "active.json", "w") as f:
            json.dump(ids, f)

    def _devin_sessions(self, force=False):
        """
        (sessions, pending, ignored) for the cwd, cached for DEVIN_CACHE_TTL
        seconds. `pending` waits on a user answer; `ignored` greeted instead
        of starting its prompt.
        """
        cached = getattr(self, "_devin_cache", None)
        now = time.monotonic()
        scope = getattr(self, "job_scope", JOB_SCOPE_PROJECT)
        cached_scope = cached[2] if cached and len(cached) > 2 else JOB_SCOPE_PROJECT
        if (not force and cached and cached_scope == scope
                and now - cached[0] < DEVIN_CACHE_TTL):
            return cached[1]
        # sessions.db is per working directory, like the jobs: every
        # directory when all projects are shown.
        sessions = list_devin_sessions(
            None if scope == JOB_SCOPE_ALL else os.getcwd()
        )
        pending, ignored = _helper.devin_session_signals()
        self._devin_cache = (now, (sessions, pending, ignored), scope)
        return sessions, pending, ignored
