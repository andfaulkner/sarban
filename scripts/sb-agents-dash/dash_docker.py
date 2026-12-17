# Part of scripts/sb-agents-dash.py: Docker tab.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashDockerMixin:
    # ── Docker tab ────────────────────────────────────────────────────

    def _docker_sync_in_flight(self):
        thread = self._docker_thread
        return thread is not None and thread.is_alive()

    def _start_docker_sync(self, announce=False, actions=None):
        """Background snapshot, run after any `actions` ((verb, ids) pairs).
        While a snapshot is running, actions queue and start right after it;
        otherwise a running sync makes this a no-op."""
        actions = list(actions or ())
        if actions:
            pending = dict(self._docker_pending)
            for verb, ids in actions:
                for cid in ids:
                    pending[cid] = _docker.DOCKER_PENDING_LABELS.get(verb, verb)
            self._docker_pending = pending
        if self._docker_sync_in_flight():
            self._docker_announce = self._docker_announce or announce
            self._docker_queued_actions = (
                list(self._docker_queued_actions) + actions
            )
            return
        self._docker_announce = self._docker_announce or announce
        self._docker_result = None
        if self._docker_dev_ports is None:
            self._docker_dev_ports = {}
        dev_ports = self._docker_dev_ports
        prev_serving = dict(self._docker_prev_serving or {})
        now = time.monotonic()
        probe = (
            self._docker_last_probe_mono is None
            or now - self._docker_last_probe_mono >= _docker.DOCKER_SERVING_SECS
        )
        if probe:
            self._docker_last_probe_mono = now

        def work():
            messages = []
            try:
                for verb, ids in actions:
                    _ok, message = _docker.container_action(verb, ids)
                    messages.append(message)
                snapshot = _docker.fetch_snapshot(dev_ports, prev_serving, probe)
            except Exception as exc:  # noqa: BLE001 - surfaced as the tab error
                snapshot = _docker.DockerSnapshot(
                    (), f"docker: {exc}", time.monotonic(), 0
                )
            acted = [cid for _verb, ids in actions for cid in ids]
            self._docker_result = (snapshot, messages, acted)

        self._docker_thread = threading.Thread(target=work, daemon=True)
        self._docker_thread.start()

    def _poll_docker_sync(self):
        """Apply a finished background snapshot. Returns True when it applied."""
        result = self._docker_result
        if result is None:
            return False
        self._docker_result = None
        snapshot, messages, acted = result
        self.docker_snapshot = snapshot
        self.docker_error = snapshot.error
        self.docker_fetched_mono = time.monotonic()
        if not snapshot.error:
            self._docker_prev_serving = {
                c.id: c.serving for c in snapshot.containers
            }
        self._docker_pending = {
            cid: label for cid, label in self._docker_pending.items()
            if cid not in set(acted)
        }
        if self.tab == TAB_DOCKER and not self.zombie_mode:
            live = {c.id for c in snapshot.containers}
            self.selected &= live
            self._docker_rebuild_keeping_cursor()
        if messages:
            self.flash_msg = "; ".join(messages)
        elif self._docker_announce:
            running = sum(_docker.is_running(c) for c in snapshot.containers)
            self.flash_msg = (
                snapshot.error if snapshot.error
                else f"Refreshed — {len(snapshot.containers)} containers "
                     f"({running} running)"
            )
        self._docker_announce = False
        queued, self._docker_queued_actions = (
            list(self._docker_queued_actions), ()
        )
        if queued:
            self._start_docker_sync(actions=queued)
        return True

    def _docker_rebuild_keeping_cursor(self):
        keep = self.rows[self.cursor]["id"] if self.rows and self.cursor < len(self.rows) else None
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)

    def _docker_rows(self):
        snapshot = self.docker_snapshot
        if snapshot is None:
            return []
        shown = _docker.filter_containers(snapshot.containers, self.search)
        return [
            {"id": c.id, "kind": ROW_DOCKER, "name": c.name,
             "selectable": True, "container": c}
            for c in _docker.sort_containers(
                shown, self.docker_sort, self.docker_sort_desc, self.docker_pins
            )
        ]

    def _docker_targets(self):
        """Containers of the selected rows (row order), else the cursor row."""
        if self.selected:
            return [
                r["container"] for r in self.rows
                if r["kind"] == ROW_DOCKER and r["id"] in self.selected
            ]
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_DOCKER:
                return [row["container"]]
        return []

    def _docker_cycle_sort(self):
        keys = _docker.DOCKER_SORT_KEYS
        idx = keys.index(self.docker_sort) if self.docker_sort in keys else -1
        self._docker_set_sort(keys[(idx + 1) % len(keys)])

    def _docker_set_sort(self, key):
        if key == self.docker_sort:
            self.docker_sort_desc = not self.docker_sort_desc
        else:
            self.docker_sort, self.docker_sort_desc = key, False
        self._docker_rebuild_keeping_cursor()

    def _docker_run_action(self, verb, containers):
        self.selected.clear()
        self._start_docker_sync(actions=[(verb, [c.id for c in containers])])

    def _docker_confirm_action(self, verb, containers):
        count = len(containers)
        noun = "container" if count == 1 else "containers"
        title = f"{verb.title()} {count} {noun}?"
        if self._confirm(title, [c.name for c in containers]):
            self._docker_run_action(verb, containers)

    def _action_docker_restart(self):
        targets = self._docker_targets()
        running = [
            c for c in targets
            if _docker.is_running(c) and c.id not in self._docker_pending
        ]
        if not running:
            self.flash_msg = (
                "Nothing to restart — stopped or busy (x starts a stopped container)"
                if targets else "Select a container first"
            )
            return
        self._docker_confirm_action("restart", running)

    def _action_docker_toggle(self):
        """x: stop the running targets, or start them when none is running."""
        targets = [
            c for c in self._docker_targets() if c.id not in self._docker_pending
        ]
        if not targets:
            self.flash_msg = "Select a container first"
            return
        running = [c for c in targets if _docker.is_running(c)]
        self._docker_confirm_action(
            "stop" if running else "start", running or targets
        )

    def _action_docker_logs(self):
        targets = self._docker_targets()
        if targets:
            self._show_docker_logs(targets[0])

    def _action_docker_info(self):
        targets = self._docker_targets()
        if not targets:
            return
        c = targets[0]
        self._show_text_modal(
            f"{c.name} — docker inspect", _docker.inspect_sections(c.id)
        )

    def _action_docker_pin(self):
        targets = self._docker_targets()
        if not targets:
            self.flash_msg = "Select a container first"
            return
        names = {c.name for c in targets}
        if names <= self.docker_pins:
            self.docker_pins = self.docker_pins - names
            verb = "Unpinned"
        else:
            self.docker_pins = self.docker_pins | names
            verb = "Pinned"
        _docker.save_docker_pins(self.docker_pins)
        self._docker_rebuild_keeping_cursor()
        self.flash_msg = f"{verb} {', '.join(sorted(names))}"

    def _action_docker_copy(self):
        targets = self._docker_targets()
        if not targets:
            self.flash_msg = "Select a container first"
            return
        if _copy_to_clipboard("\n".join(c.name for c in targets)):
            self.flash_msg = f"Copied {len(targets)} name(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _action_docker_refresh(self):
        self._start_docker_sync(announce=True)
        self.flash_msg = "Refreshing containers…"

    def _show_docker_logs(self, container):
        """Full-screen follow viewer over `docker logs -f` for one container."""
        lines, lock = [], threading.Lock()
        try:
            proc = subprocess.Popen(
                [_docker.DOCKER_BIN, "logs", "-f", "--tail", "300",
                 "--timestamps", container.id],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace",
            )
        except OSError as exc:
            self.flash_msg = f"docker logs failed: {exc}"
            return

        def read():
            for raw in proc.stdout:
                stamp, _, body = raw.rstrip("\n").partition(" ")
                text = strip_control_chars(
                    _docker.ANSI_RE.sub("", body).replace("\t", "    "), keep=""
                )
                with lock:
                    lines.append((_docker.local_stamp(stamp), text))
                    del lines[:-_docker.DOCKER_LOG_LINES]

        threading.Thread(target=read, daemon=True).start()
        follow, stamps, scroll = True, True, 0
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                visible = max(1, h - 3)
                with lock:
                    snap = list(lines)
                top_max = max(0, len(snap) - visible)
                scroll = top_max if follow else max(0, min(scroll, top_max))
                self.scr.erase()
                head = (
                    f" {container.name} — logs  "
                    f"[{'follow' if follow else 'paused'}]  {len(snap)} lines"
                )
                self._safe_addstr(0, 0, head, curses.A_BOLD)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, (stamp, text) in enumerate(snap[scroll:scroll + visible]):
                    if stamps:
                        self._safe_addstr(
                            2 + i, 0, stamp, curses.color_pair(C_DIM) | curses.A_DIM
                        )
                        self._safe_addstr(2 + i, 9, text)
                    else:
                        self._safe_addstr(2 + i, 0, text)
                self._safe_addstr(
                    h - 1, 0,
                    " ↑/↓ PgUp/PgDn scroll · G/End=follow · f=follow toggle · "
                    "t=timestamps · q/Esc/← close",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                    if ch == 27:
                        return
                if ch in (ord("q"), ord("h"), curses.KEY_LEFT):
                    return
                if ch in (curses.KEY_UP, ord("k")):
                    follow, scroll = False, scroll - 1
                elif ch in (curses.KEY_DOWN, ord("j")):
                    scroll += 1
                elif ch in (4, curses.KEY_SF):
                    scroll += JUMP_ROWS
                elif ch in (21, curses.KEY_SR):
                    follow, scroll = False, scroll - JUMP_ROWS
                elif ch == curses.KEY_PPAGE:
                    follow, scroll = False, scroll - visible
                elif ch in (curses.KEY_NPAGE, ord(" ")):
                    scroll += visible
                elif ch in (curses.KEY_HOME, ord("g")):
                    follow, scroll = False, 0
                elif ch in (curses.KEY_END, ord("G")):
                    follow = True
                elif ch == ord("f"):
                    follow = not follow
                elif ch == ord("t"):
                    stamps = not stamps
                if (not follow and scroll >= top_max
                        and ch in (curses.KEY_DOWN, ord("j"), curses.KEY_NPAGE, ord(" "))):
                    follow = True
        finally:
            self._enable_mouse()
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _docker_title_counts(self):
        snapshot = self.docker_snapshot
        if snapshot is None:
            return ""
        containers = snapshot.containers
        running = sum(_docker.is_running(c) for c in containers)
        return (
            f" {len(containers)} containers  {running} running  "
            f"{len(containers) - running} stopped"
        )

    def _docker_title_opts(self):
        if self._docker_sync_in_flight() and (
            self.docker_snapshot is None or self._docker_announce
        ):
            return "  fetching…"
        if self.docker_error:
            return "  docker unreachable"
        arrow = "▼" if self.docker_sort_desc else "▲"
        opts = f"  sort:{self.docker_sort}{arrow}"
        if self.docker_fetched_mono is not None:
            ago = int(time.monotonic() - self.docker_fetched_mono)
            opts += f"  fetched {ago}s ago"
        return opts

    def _draw_docker(self, h, w):
        lay = self._layout()
        self._docker_header_spans = []
        for text, key, x0, x1 in _docker.format_container_header(
            w, self.docker_sort, self.docker_sort_desc
        ):
            active = key == self.docker_sort and key is not None
            attr = (
                curses.A_BOLD | curses.A_UNDERLINE if active else curses.A_DIM
            )
            self._safe_addstr(lay.header_y, x0, text.rstrip(), attr)
            if key:
                self._docker_header_spans.append((x0, x1, key))
        self._safe_addstr(lay.sep_y, 0, "─" * max(0, w - 1), curses.A_DIM)
        status = f" {self.cursor + 1 if self.rows else 0}/{len(self.rows)} "
        self._safe_addstr(
            lay.sep_y, max(0, w - len(status) - 2), status, curses.A_DIM
        )
        if not self.rows:
            if self.docker_snapshot is None:
                msg = "Fetching containers…"
            elif self.docker_error:
                msg = f"{self.docker_error}  (r retries)"
            elif self.search:
                msg = "No containers match — Esc clears the filter"
            else:
                msg = "No containers"
            self._safe_addstr(lay.rows_y, 1, msg, curses.color_pair(C_DIM) | curses.A_DIM)
            return
        tone_attrs = self._docker_tone_attrs()
        bottom = h - 2
        row_y = lay.rows_y
        ri = self.scroll
        while row_y < bottom and ri < len(self.rows):
            row = self.rows[ri]
            c = row["container"]
            segments = _docker.format_container_row(
                c, w, c.name in self.docker_pins,
                pending=self._docker_pending.get(c.id),
            )
            base = Dashboard._cursor_attr(self, ri == self.cursor)
            x = 0
            if row["id"] in self.selected:
                segments[0] = (segments[0][0][0] + "●", segments[0][1])
            for text, tone in segments:
                self._safe_addstr(row_y, x, text, base | tone_attrs.get(tone, 0))
                x += display_width(text)
            if base:
                self._safe_addstr(row_y, x, " " * max(0, w - 1 - x), base)
            elif ri == self.cursor and row["id"] not in self.selected:
                self._safe_addstr(row_y, 1, HOLLOW_CURSOR_GLYPH, curses.A_BOLD)
            row_y += 1
            ri += 1
        self._safe_addstr(
            h - 2, 0, _docker.format_totals([r["container"] for r in self.rows]),
            curses.color_pair(C_DIM) | curses.A_DIM,
        )

    @staticmethod
    def _docker_tone_attrs():
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        return {
            _docker.TONE_RUNNING: curses.color_pair(C_GREEN),
            _docker.TONE_STOPPED: dim,
            _docker.TONE_READY: curses.color_pair(C_GREEN),
            _docker.TONE_BUSY: curses.color_pair(C_YELLOW),
            _docker.TONE_ERROR: curses.color_pair(C_RED) | curses.A_BOLD,
            _docker.TONE_TRANSITION: curses.color_pair(C_CYAN),
            _docker.TONE_MUTED: dim,
            _docker.TONE_PIN: curses.color_pair(C_YELLOW),
        }

    def _docker_mouse(self, mx, my, bstate):
        if bstate & curses.BUTTON4_PRESSED:
            self._move_cursor(-3)
            return
        if self._is_wheel_down(bstate):
            self._move_cursor(3)
            return
        click = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if not bstate & click:
            return
        lay = self._layout()
        if my == lay.header_y:
            for x0, x1, key in self._docker_header_spans or ():
                if x0 <= mx < x1:
                    self._docker_set_sort(key)
                    return
            return
        ri = self.scroll + my - lay.rows_y
        if my < lay.rows_y or not 0 <= ri < len(self.rows):
            return
        self.cursor = ri
        self._clamp_scroll()
        if bstate & curses.BUTTON1_DOUBLE_CLICKED:
            self._action_docker_logs()

    def _handle_docker_key(self, ch):
        nrows = len(self.rows)
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if self._cursor_at_top():
                self._tab_focus = TABS.index(TAB_DOCKER)
            else:
                self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
            self._action_docker_logs()
        elif ch == ord("i"):
            self._action_docker_info()
        elif ch == ord("R"):
            self._action_docker_restart()
        elif ch == ord("x"):
            self._action_docker_toggle()
        elif ch in (ord("t"), ord("p")):
            self._action_docker_pin()
        elif ch == ord("s"):
            self._docker_cycle_sort()
        elif ch == ord("r"):
            self._action_docker_refresh()
        elif ch == ord("y"):
            self._action_docker_copy()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True
