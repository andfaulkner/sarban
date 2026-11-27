#!/usr/bin/env python3
"""Unit tests for the Docker tab in cb-agents-dash.

Never calls the real `docker`.

Run directly:  python3 tests/cb-agents/test_dash_docker.py
"""

import curses
import importlib.util
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
dd = dash._docker

DOCKER = dash.TABS.index(dash.TAB_DOCKER)


def container(name, state="running", phase=None, cid=None, **kw):
    fields = dict(
        id=cid or name[:12], name=name, image="img", state=state,
        status="Up 5 minutes" if state == "running" else "Exited (0) 2 hours ago",
        uptime_secs=300 if state == "running" else 0,
        phase=phase or ("running" if state == "running" else "stopped"),
        serving=None, cpu_pct=1.5, mem_bytes=50 << 20, mem_limit=2 << 30,
        mem_pct=2.4, net_rx=1024, net_tx=2048, pids=3, ports="",
    )
    fields.update(kw)
    return dd.Container(**fields)


def snapshot(*containers, error=""):
    return dd.DockerSnapshot(tuple(containers), error, time.monotonic(), 2 << 30)


def make_dash(tab=dash.TAB_DOCKER, containers=None, snap=True):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 120)
    d.tab = tab
    d._tab_state = {}
    d.cursor = 0
    d.scroll = 0
    d.selected = set()
    d.search = ""
    d.searching = False
    d.rows = []
    d.jobs = []
    d.zombie_mode = False
    d.flash_msg = ""
    d.sort_idx = d.group_idx = 0
    d.hidden_columns = set()
    d.total_jobs = 0
    d.prs = {k: [] for k in dash.PR_KINDS}
    d.last_reload = time.monotonic()
    d.docker_pins = frozenset()
    d._docker_dev_ports = {}
    d._docker_prev_serving = {}
    if containers is None:
        containers = [
            container("web"), container("api"), container("db", state="exited"),
        ]
    if snap:
        d.docker_snapshot = snapshot(*containers)
        d.docker_fetched_mono = time.monotonic()
    real_rebuild = d._rebuild_rows
    d._rebuild_rows = lambda: real_rebuild() if d.tab == dash.TAB_DOCKER else None
    d._rebuild_rows()
    return d


def row_names(d):
    return [r["name"] for r in d.rows]


def draw_texts(d, h=40, w=120):
    d.scr.getmaxyx.return_value = (h, w)
    d.scr.addnstr.reset_mock()
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_system_ram", return_value=""), \
            mock.patch.object(dash, "_get_effort", return_value=[]), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return [c.args[2] for c in d.scr.addnstr.call_args_list]


class TabSwitchTests(unittest.TestCase):
    def test_tabs_list(self):
        self.assertEqual(dash.TABS[-1], dash.TAB_DOCKER)

    def test_four_key(self):
        d = make_dash(tab=dash.TAB_JOBS, snap=False)
        d._switch_tab = mock.Mock()
        d._handle_key(ord("4"))
        d._switch_tab.assert_called_once_with(dash.TAB_DOCKER)

    def test_bracket_navigation(self):
        d = make_dash(tab=dash.TAB_JIRA, snap=False)
        d._switch_tab = mock.Mock()
        d._handle_key(ord("]"))
        d._switch_tab.assert_called_once_with(dash.TAB_DOCKER)
        d = make_dash(snap=False)
        d._switch_tab = mock.Mock()
        d._handle_key(ord("]"))
        d._switch_tab.assert_called_once_with(dash.TAB_JOBS)

    def test_switch_starts_sync(self):
        d = make_dash(tab=dash.TAB_JOBS, snap=False)
        d._jira_cursor_key = lambda: None
        d.jira_scroll = 0
        d._start_docker_sync = mock.Mock()
        d._switch_tab(dash.TAB_DOCKER)
        self.assertEqual(d.tab, dash.TAB_DOCKER)
        d._start_docker_sync.assert_called_once_with()


class RowTests(unittest.TestCase):
    def test_rows_sorted_running_first(self):
        d = make_dash()
        self.assertEqual(row_names(d), ["api", "web", "db"])
        self.assertTrue(all(r["kind"] == dash.ROW_DOCKER for r in d.rows))
        self.assertTrue(all(r["selectable"] for r in d.rows))

    def test_pinned_first(self):
        d = make_dash()
        d.docker_pins = frozenset({"db"})
        d._rebuild_rows()
        self.assertEqual(row_names(d), ["db", "api", "web"])

    def test_filter(self):
        d = make_dash()
        d.search = "-web exited"
        d._rebuild_rows()
        self.assertEqual(row_names(d), ["db"])

    def test_no_snapshot_no_rows(self):
        self.assertEqual(make_dash(snap=False).rows, [])

    def test_row_height_tolerates_docker_rows(self):
        d = make_dash()
        self.assertEqual(d._row_height(0, 120), 1)
        d.show_full_name = True
        d._clamp_scroll()


class KeyTests(unittest.TestCase):
    def test_up_at_top_focuses_tab_strip(self):
        d = make_dash()
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d._tab_focus, DOCKER)

    def test_up_not_at_top_moves(self):
        d = make_dash()
        d.cursor = 1
        d._handle_key(curses.KEY_UP)
        self.assertEqual(d.cursor, 0)
        self.assertIsNone(d._tab_focus)

    def test_down_and_select(self):
        d = make_dash()
        d._handle_key(curses.KEY_DOWN)
        d._handle_key(ord(" "))
        self.assertEqual(d.selected, {"web"})

    def test_filter_key(self):
        d = make_dash()
        d._handle_key(ord("/"))
        self.assertTrue(d.searching)

    def test_esc_clears_kept_filter(self):
        d = make_dash()
        d.search = "web"
        d._rebuild_rows()
        d._read_escape_seq = lambda: ""
        d._confirm_quit = mock.Mock()
        d._handle_key(27)
        self.assertEqual(d.search, "")
        self.assertEqual(len(d.rows), 3)
        d._confirm_quit.assert_not_called()

    def test_restart_confirms_then_syncs(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=True)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("R"))
        title, items = d._confirm.call_args.args
        self.assertIn("Restart", title)
        self.assertEqual(items, ["api"])
        d._start_docker_sync.assert_called_once_with(
            actions=[("restart", ["api"])]
        )

    def test_restart_declined(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=False)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("R"))
        d._start_docker_sync.assert_not_called()

    def test_restart_uses_selection(self):
        d = make_dash()
        d.selected = {"web", "api", "db"}
        d._confirm = mock.Mock(return_value=True)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("R"))
        self.assertEqual(d._confirm.call_args.args[1], ["api", "web"])
        d._start_docker_sync.assert_called_once_with(
            actions=[("restart", ["api", "web"])]
        )
        self.assertEqual(d.selected, set())

    def test_restart_refused_on_stopped(self):
        d = make_dash()
        d.cursor = 2
        d._confirm = mock.Mock()
        d._handle_key(ord("R"))
        d._confirm.assert_not_called()
        self.assertIn("Nothing to restart", d.flash_msg)

    def test_restart_refused_while_pending(self):
        d = make_dash()
        d._docker_pending = {"api": "restarting…"}
        d._confirm = mock.Mock()
        d._handle_key(ord("R"))
        d._confirm.assert_not_called()
        self.assertTrue(d.flash_msg)

    def test_x_stops_running(self):
        d = make_dash()
        d._confirm = mock.Mock(return_value=True)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("x"))
        self.assertIn("Stop", d._confirm.call_args.args[0])
        d._start_docker_sync.assert_called_once_with(actions=[("stop", ["api"])])

    def test_x_starts_stopped(self):
        d = make_dash()
        d.cursor = 2
        d._confirm = mock.Mock(return_value=True)
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("x"))
        self.assertIn("Start", d._confirm.call_args.args[0])
        d._start_docker_sync.assert_called_once_with(actions=[("start", ["db"])])

    def test_s_cycles_sort(self):
        d = make_dash()
        seen = [d.docker_sort]
        for _ in range(len(dd.DOCKER_SORT_KEYS)):
            d._handle_key(ord("s"))
            seen.append(d.docker_sort)
        self.assertEqual(seen[0], "name")
        self.assertEqual(seen[1], "state")
        self.assertEqual(seen[-1], "name")
        self.assertFalse(d.docker_sort_desc)

    def test_pin_toggle_saves(self):
        d = make_dash()
        with mock.patch.object(dd, "save_docker_pins") as save:
            d._handle_key(ord("t"))
            self.assertEqual(d.docker_pins, {"api"})
            save.assert_called_with({"api"})
            d._handle_key(ord("p"))
            self.assertEqual(d.docker_pins, frozenset())
            save.assert_called_with(frozenset())

    def test_pin_keeps_cursor_on_container(self):
        d = make_dash()
        d.cursor = 1
        with mock.patch.object(dd, "save_docker_pins"):
            d._handle_key(ord("t"))
        self.assertEqual(d.rows[d.cursor]["name"], "web")
        self.assertEqual(row_names(d)[0], "web")

    def test_refresh_key(self):
        d = make_dash()
        d._start_docker_sync = mock.Mock()
        d._handle_key(ord("r"))
        d._start_docker_sync.assert_called_once_with(announce=True)
        self.assertIn("Refreshing", d.flash_msg)

    def test_copy_names(self):
        d = make_dash()
        d.selected = {"web", "api"}
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            d._handle_key(ord("y"))
        cp.assert_called_once_with("api\nweb")

    def test_enter_opens_logs(self):
        for key in (10, ord("l"), curses.KEY_RIGHT):
            with self.subTest(key=key):
                d = make_dash()
                d._show_docker_logs = mock.Mock()
                d._handle_key(key)
                d._show_docker_logs.assert_called_once()
                self.assertEqual(d._show_docker_logs.call_args.args[0].name, "api")

    def test_info_modal(self):
        d = make_dash()
        d._show_text_modal = mock.Mock()
        with mock.patch.object(dd, "inspect_sections", return_value=[("Image", "x")]):
            d._handle_key(ord("i"))
        title, sections = d._show_text_modal.call_args.args
        self.assertIn("api", title)
        self.assertEqual(sections, [("Image", "x")])

    def test_actions_menu_entries(self):
        running = dash.docker_action_entries(container("a"), 1)
        stopped = dash.docker_action_entries(container("a", state="exited"), 1)
        self.assertIn("Stop…", [e[0] for e in running])
        self.assertIn("Start…", [e[0] for e in stopped])
        for entry in running:
            self.assertTrue(hasattr(dash.Dashboard, entry[2]), entry)
        multi = [e[2] for e in dash.docker_action_entries(container("a"), 3)]
        self.assertNotIn("_action_docker_logs", multi)

    def test_dot_opens_menu(self):
        d = make_dash()
        d._action_menu = mock.Mock()
        d._handle_key(ord("."))
        d._action_menu.assert_called_once()


class MouseTests(unittest.TestCase):
    def header_x(self, d, column_id):
        cell = next(c for c in dd.docker_layout(120) if c.column.id == column_id)
        return cell.x0 + 1

    def click(self, d, x, y, bstate=curses.BUTTON1_CLICKED):
        d._on_mouse(x, y, bstate)

    def test_header_click_flips_active_column(self):
        d = make_dash()
        draw_texts(d)
        lay = d._layout()
        self.click(d, self.header_x(d, "name"), lay.header_y)
        self.assertTrue(d.docker_sort_desc)
        self.assertEqual(d.docker_sort, "name")
        self.click(d, self.header_x(d, "name"), lay.header_y)
        self.assertFalse(d.docker_sort_desc)

    def test_header_click_new_column_ascending(self):
        d = make_dash()
        d.docker_sort_desc = True
        draw_texts(d)
        self.click(d, self.header_x(d, "cpu"), d._layout().header_y)
        self.assertEqual(d.docker_sort, "cpu")
        self.assertFalse(d.docker_sort_desc)

    def test_sort_span_click_cycles(self):
        d = make_dash()
        draw_texts(d)
        x0, _ = d._docker_sort_span
        self.click(d, x0 + 3, dash.TABS_Y)
        self.assertEqual(d.docker_sort, "state")

    def test_row_click_and_double_click(self):
        d = make_dash()
        d._show_docker_logs = mock.Mock()
        rows_y = d._layout().rows_y
        self.click(d, 10, rows_y + 1)
        self.assertEqual(d.cursor, 1)
        d._show_docker_logs.assert_not_called()
        self.click(d, 10, rows_y + 2, curses.BUTTON1_DOUBLE_CLICKED)
        self.assertEqual(d.cursor, 2)
        d._show_docker_logs.assert_called_once()

    def test_click_below_rows_ignored(self):
        d = make_dash()
        self.click(d, 10, d._layout().rows_y + 10)
        self.assertEqual(d.cursor, 0)

    def test_wheel(self):
        d = make_dash()
        d._on_mouse(10, 10, curses.BUTTON4_PRESSED)
        self.assertEqual(d.cursor, 0)
        d._move_cursor = mock.Mock()
        d._on_mouse(10, 10, curses.BUTTON4_PRESSED)
        d._move_cursor.assert_called_with(-3)

    def test_tab_click_switches_from_docker(self):
        d = make_dash()
        draw_texts(d)
        d._switch_tab = mock.Mock()
        x0, x1, name = d._tab_spans[0]
        self.click(d, x0 + 1, dash.TABS_Y)
        d._switch_tab.assert_called_once_with(name)


class SyncTests(unittest.TestCase):
    def test_start_sync_runs_actions_then_fetch(self):
        d = make_dash(snap=False)
        order = []
        snap = snapshot(container("web"))

        def fake_action(verb, ids):
            order.append(("action", verb, tuple(ids)))
            return True, "Restarted 1 container(s)"

        def fake_fetch(dev_ports, prev_serving, probe):
            order.append(("fetch", probe))
            return snap

        with mock.patch.object(dd, "container_action", fake_action), \
                mock.patch.object(dd, "fetch_snapshot", fake_fetch):
            d._start_docker_sync(actions=[("restart", ["web"])])
            self.assertEqual(d._docker_pending, {"web": "restarting…"})
            d._docker_thread.join(5)
        self.assertEqual(order, [("action", "restart", ("web",)), ("fetch", True)])
        self.assertTrue(d._poll_docker_sync())
        self.assertEqual(d._docker_pending, {})
        self.assertEqual(d.flash_msg, "Restarted 1 container(s)")
        self.assertEqual(row_names(d), ["web"])

    def test_probe_throttled(self):
        d = make_dash(snap=False)
        probes = []
        with mock.patch.object(
            dd, "fetch_snapshot",
            lambda dev, prev, probe: probes.append(probe) or snapshot(),
        ):
            d._start_docker_sync()
            d._docker_thread.join(5)
            d._start_docker_sync()
            d._docker_thread.join(5)
        self.assertEqual(probes, [True, False])

    def test_sync_noop_while_running_but_queues_actions(self):
        d = make_dash(snap=False)
        d._docker_thread = mock.Mock()
        d._docker_thread.is_alive.return_value = True
        with mock.patch.object(dd, "fetch_snapshot") as fetch:
            d._start_docker_sync()
            d._start_docker_sync(actions=[("stop", ["web"])])
        fetch.assert_not_called()
        self.assertEqual(d._docker_queued_actions, [("stop", ["web"])])
        self.assertEqual(d._docker_pending, {"web": "stopping…"})

    def test_poll_starts_queued_actions(self):
        d = make_dash(snap=False)
        d._docker_queued_actions = [("stop", ["web"])]
        d._docker_result = (snapshot(container("web")), [], [])
        d._start_docker_sync = mock.Mock()
        d._poll_docker_sync()
        d._start_docker_sync.assert_called_once_with(actions=[("stop", ["web"])])
        self.assertEqual(d._docker_queued_actions, ())

    def test_poll_applies_result_and_keeps_cursor(self):
        d = make_dash()
        d.cursor = 1
        self.assertEqual(d.rows[1]["name"], "web")
        d._docker_pending = {"web": "restarting…"}
        d._docker_result = (
            snapshot(
                container("aaa"), container("api"), container("web"),
                container("db", state="exited"),
            ),
            [], ["web"],
        )
        self.assertTrue(d._poll_docker_sync())
        self.assertEqual(row_names(d), ["aaa", "api", "web", "db"])
        self.assertEqual(d.rows[d.cursor]["name"], "web")
        self.assertEqual(d._docker_pending, {})
        self.assertEqual(d.docker_error, "")
        self.assertIsNotNone(d.docker_fetched_mono)

    def test_poll_without_result(self):
        self.assertFalse(make_dash()._poll_docker_sync())

    def test_poll_prunes_selection_and_records_serving(self):
        d = make_dash()
        d.selected = {"web", "gone"}
        d._docker_result = (
            snapshot(container("web", serving=True, phase="ready")), [], [],
        )
        d._poll_docker_sync()
        self.assertEqual(d.selected, {"web"})
        self.assertEqual(d._docker_prev_serving, {"web": True})

    def test_poll_error_keeps_error_and_clears_rows(self):
        d = make_dash()
        d._docker_result = (snapshot(error="Docker daemon not reachable"), [], [])
        d._poll_docker_sync()
        self.assertEqual(d.docker_error, "Docker daemon not reachable")
        self.assertEqual(d.rows, [])

    def test_announce_flash(self):
        d = make_dash()
        d._docker_announce = True
        d._docker_result = (snapshot(container("a"), container("b", state="exited")), [], [])
        d._poll_docker_sync()
        self.assertEqual(d.flash_msg, "Refreshed — 2 containers (1 running)")
        self.assertFalse(d._docker_announce)

    def test_poll_off_tab_does_not_rebuild(self):
        d = make_dash()
        d.tab = dash.TAB_JOBS
        d._rebuild_rows = mock.Mock()
        d._docker_result = (snapshot(container("a")), [], [])
        d._poll_docker_sync()
        d._rebuild_rows.assert_not_called()
        self.assertEqual(len(d.docker_snapshot.containers), 1)

    def test_auto_refresh_on_docker_tab_when_stale(self):
        d = make_dash()
        d.last_reload = time.monotonic()
        d._start_docker_sync = mock.Mock()
        d.docker_fetched_mono = time.monotonic()
        with mock.patch.object(dash, "auto_refresh_secs", return_value=0), \
                mock.patch.object(dash, "activity_refresh_secs", return_value=0), \
                mock.patch.object(dash, "pr_refresh_secs", return_value=0):
            d._maybe_auto_refresh()
            d._start_docker_sync.assert_not_called()
            d.docker_fetched_mono = time.monotonic() - 60
            d._maybe_auto_refresh()
            d._start_docker_sync.assert_called_once_with()

    def test_auto_refresh_off_when_secs_zero(self):
        d = make_dash()
        d.docker_fetched_mono = time.monotonic() - 60
        d._start_docker_sync = mock.Mock()
        with mock.patch.object(dd, "docker_refresh_secs", return_value=0), \
                mock.patch.object(dash, "auto_refresh_secs", return_value=0), \
                mock.patch.object(dash, "activity_refresh_secs", return_value=0), \
                mock.patch.object(dash, "pr_refresh_secs", return_value=0):
            d._maybe_auto_refresh()
        d._start_docker_sync.assert_not_called()

    def test_no_auto_refresh_off_tab(self):
        d = make_dash(tab=dash.TAB_PRS)
        d.docker_fetched_mono = time.monotonic() - 600
        d._start_docker_sync = mock.Mock()
        d.prs_fetched_at = None
        with mock.patch.object(dash, "auto_refresh_secs", return_value=0), \
                mock.patch.object(dash, "activity_refresh_secs", return_value=0), \
                mock.patch.object(dash, "pr_refresh_secs", return_value=0):
            d._maybe_auto_refresh()
        d._start_docker_sync.assert_not_called()


class DrawTests(unittest.TestCase):
    def test_tab_strip_and_columns(self):
        texts = draw_texts(make_dash())
        joined = "\n".join(texts)
        self.assertIn("4:Docker", joined)
        for label in ("NAME", "STATE", "PHASE", "CPU%", "MEM"):
            self.assertIn(label, joined)

    def test_rows_and_counts(self):
        texts = draw_texts(make_dash())
        joined = "\n".join(texts)
        self.assertTrue(any("api" in t for t in texts))
        self.assertIn("3 containers  2 running  1 stopped", joined)
        self.assertIn("TOTAL", joined)
        self.assertIn("sort:name▲", joined)

    def test_pin_marker_and_selection(self):
        d = make_dash()
        d.docker_pins = frozenset({"web"})
        d.selected = {"api"}
        d._rebuild_rows()
        texts = draw_texts(d)
        self.assertIn("★ ", texts)
        self.assertTrue(any(t.startswith(" ●") or t == " ●" for t in texts))

    def test_pending_phase_text(self):
        d = make_dash()
        d._docker_pending = {"api": "restarting…"}
        self.assertTrue(any("restarting…" in t for t in draw_texts(d)))

    def test_fetching_empty_state(self):
        d = make_dash(snap=False)
        self.assertIn("Fetching containers…", draw_texts(d))

    def test_no_containers_state(self):
        d = make_dash(containers=[])
        self.assertIn("No containers", draw_texts(d))

    def test_no_match_state(self):
        d = make_dash()
        d.search = "zzz"
        d._rebuild_rows()
        texts = draw_texts(d)
        self.assertTrue(any("No containers match — Esc clears the filter" in t for t in texts))

    def test_error_state(self):
        d = make_dash(snap=False)
        d.docker_snapshot = snapshot(error="Docker daemon not reachable")
        d.docker_error = "Docker daemon not reachable"
        d._rebuild_rows()
        texts = draw_texts(d)
        self.assertTrue(any("Docker daemon not reachable  (r retries)" in t for t in texts))
        self.assertTrue(any("docker unreachable" in t for t in texts))

    def test_footer(self):
        texts = draw_texts(make_dash())
        self.assertTrue(any("R=restart" in t and "1-4=tabs" in t for t in texts))

    def test_single_refresh(self):
        d = make_dash()
        draw_texts(d)
        self.assertEqual(d.scr.refresh.call_count, 1)

    def test_narrow_terminal_draws(self):
        texts = draw_texts(make_dash(), h=24, w=60)
        joined = "\n".join(texts)
        self.assertIn("NAME", joined)
        self.assertNotIn("NET I/O", joined)

    def test_long_list_scrolls_with_totals_reserved(self):
        d = make_dash(containers=[container(f"c{i:02d}") for i in range(60)])
        d.scr.getmaxyx.return_value = (20, 120)
        d.cursor = 59
        d._clamp_scroll()
        texts = draw_texts(d, h=20, w=120)
        self.assertTrue(any("c59" in t for t in texts))
        self.assertTrue(any("TOTAL" in t for t in texts))


class LogsModalTests(unittest.TestCase):
    def run_modal(self, keys, lines):
        d = make_dash()
        it = iter(keys)
        d._getch = lambda: next(it, ord("q"))
        d._disable_mouse = mock.Mock()
        d._enable_mouse = mock.Mock()
        proc = mock.Mock()
        proc.stdout = iter(lines)
        proc.wait.return_value = 0
        with mock.patch.object(dash.subprocess, "Popen", return_value=proc) as popen, \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._show_docker_logs(container("api", cid="abc123"))
        return d, proc, popen

    def test_follows_and_cleans_up(self):
        lines = [
            "2026-10-15T17:30:46.909Z \x1b[32mhello\x1b[0m world\n",
            "2026-10-15T17:30:47.001Z second\n",
        ]
        d, proc, popen = self.run_modal([-1, -1, ord("t"), -1], lines)
        argv = popen.call_args.args[0]
        self.assertEqual(argv[1:3], ["logs", "-f"])
        self.assertEqual(argv[-1], "abc123")
        self.assertIn("--timestamps", argv)
        d._disable_mouse.assert_called_once()
        d._enable_mouse.assert_called_once()
        proc.terminate.assert_called_once()
        self.assertGreater(d.scr.refresh.call_count, 0)

    def test_cleanup_on_error(self):
        d = make_dash()
        d._getch = mock.Mock(side_effect=RuntimeError("boom"))
        d._disable_mouse = mock.Mock()
        d._enable_mouse = mock.Mock()
        proc = mock.Mock(stdout=iter([]))
        proc.wait.return_value = 0
        with mock.patch.object(dash.subprocess, "Popen", return_value=proc), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            with self.assertRaises(RuntimeError):
                d._show_docker_logs(container("api"))
        d._enable_mouse.assert_called_once()
        proc.terminate.assert_called_once()

    def test_popen_failure_flashes(self):
        d = make_dash()
        with mock.patch.object(dash.subprocess, "Popen", side_effect=FileNotFoundError("x")):
            d._show_docker_logs(container("api"))
        self.assertIn("docker logs failed", d.flash_msg)

    def test_draws_stripped_lines_and_header(self):
        d = make_dash()
        it = iter([-1, -1])
        d._getch = lambda: next(it, ord("q"))
        d._disable_mouse = d._enable_mouse = mock.Mock()
        proc = mock.Mock(stdout=iter(["2026-10-15T17:30:46.909Z \x1b[32mhello\x1b[0m\n"]))
        proc.wait.return_value = 0
        written = []
        d._safe_addstr = lambda y, x, text, attr=0: written.append(text)
        with mock.patch.object(dash.subprocess, "Popen", return_value=proc), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            import threading
            real_start = threading.Thread.start

            def start_and_join(self_thread):
                real_start(self_thread)
                self_thread.join(2)

            with mock.patch.object(threading.Thread, "start", start_and_join):
                d._show_docker_logs(container("api"))
        joined = "\n".join(written)
        self.assertIn("api — logs", joined)
        self.assertIn("hello", joined)
        self.assertNotIn("\x1b", joined)
        self.assertIn(dd.local_stamp("2026-10-15T17:30:46"), joined)


class HelpTests(unittest.TestCase):
    def test_help_sections(self):
        d = make_dash()
        titles = [t for t, _ in d._help_sections()]
        self.assertIn("Containers", titles)
        self.assertIn("Tabs", titles)

    def test_tabs_help_mentions_docker(self):
        keys = dict(dash.Dashboard.HELP_TABS[0][1])
        self.assertIn("1 / 2 / 3 / 4", keys)
        self.assertIn("Docker", keys["1 / 2 / 3 / 4"])


if __name__ == "__main__":
    unittest.main()
