#!/usr/bin/env python3
"""Unit tests for the Docker data layer (scripts/sb-agents-docker.py).

Never calls the real `docker`.

Run directly:  python3 tests/sb-agents/test_docker_data.py
"""

import datetime
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_PREFIX_PATCH = mock.patch.dict(os.environ, {"SB_AGENTS_DOCKER_DEV_PREFIXES": "web-", "SB_DOCKER_DEV_PREFIXES": ""})


def setUpModule():
    _PREFIX_PATCH.start()


def tearDownModule():
    _PREFIX_PATCH.stop()


_spec = importlib.util.spec_from_file_location(
    "docker_data", SCRIPTS_DIR / "sb-agents-docker.py"
)
dd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dd)

PS_LINE = json.dumps({
    "ID": "c5aa44fa1376", "Names": "thirsty_khorana", "Image": "mcp/playwright",
    "State": "running", "Status": "Up 36 hours", "RunningFor": "36 hours ago",
    "Ports": "", "CreatedAt": "2026-10-15 10:30:46 -0700 PDT",
})
STATS_LINE = json.dumps({
    "ID": "c5aa44fa1376", "Name": "thirsty_khorana", "CPUPerc": "0.00%",
    "MemUsage": "60.06MiB / 1.913GiB", "MemPerc": "3.07%",
    "NetIO": "1.78kB / 126B", "PIDs": "7",
})


def make(name="web", state="running", phase=None, **kw):
    fields = dict(
        id=name[:12], name=name, image="img", state=state,
        status="Up 5 minutes" if state == "running" else "Exited (0) 2 hours ago",
        uptime_secs=300 if state == "running" else 0,
        phase=phase or ("running" if state == "running" else "stopped"),
        serving=None, cpu_pct=1.5, mem_bytes=50 << 20, mem_limit=2 << 30,
        mem_pct=2.4, net_rx=1024, net_tx=2048, pids=3, ports="",
    )
    fields.update(kw)
    return dd.Container(**fields)


def completed(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class ParseTests(unittest.TestCase):
    def test_parse_ps_json(self):
        rows = dd.parse_ps_json(f"\n{PS_LINE}\nnot json\n{{broken\n")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "c5aa44fa1376")
        self.assertEqual(rows[0]["name"], "thirsty_khorana")
        self.assertEqual(rows[0]["state"], "running")
        self.assertEqual(rows[0]["status"], "Up 36 hours")

    def test_parse_stats_json(self):
        rows = dd.parse_stats_json(f"{STATS_LINE}\n\ngarbage\n")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["cpu_pct"], 0.0)
        self.assertAlmostEqual(r["mem_bytes"], 60.06 * (1 << 20), delta=1)
        self.assertAlmostEqual(r["mem_limit"], 1.913 * (1 << 30), delta=2)
        self.assertEqual(r["mem_pct"], 3.07)
        self.assertEqual((r["net_rx"], r["net_tx"]), (1780, 126))
        self.assertEqual(r["pids"], 7)

    def test_parse_size(self):
        self.assertEqual(dd.parse_size("60MiB"), 60 << 20)
        self.assertEqual(dd.parse_size("2GiB"), 2 << 30)
        self.assertEqual(dd.parse_size("1.5kB"), 1500)
        self.assertEqual(dd.parse_size("126B"), 126)
        self.assertEqual(dd.parse_size("3MB"), 3_000_000)
        self.assertEqual(dd.parse_size("--"), 0)

    def test_fmt_bytes(self):
        self.assertEqual(dd.fmt_bytes(500), "500B")
        self.assertEqual(dd.fmt_bytes(2048), "2K")
        self.assertEqual(dd.fmt_bytes(60 << 20), "60M")
        self.assertEqual(dd.fmt_bytes(3 << 30), "3.0G")

    def test_uptime(self):
        self.assertEqual(dd.parse_uptime_secs("Up 36 hours"), 129600)
        self.assertEqual(dd.parse_uptime_secs("Up About a minute"), 60)
        self.assertEqual(dd.parse_uptime_secs("Up 5 seconds (healthy)"), 5)
        self.assertEqual(dd.parse_uptime_secs("Exited (0) 2 hours ago"), 0)

    def test_local_stamp(self):
        utc = datetime.datetime(2026, 10, 17, 6, 29, 41, tzinfo=datetime.timezone.utc)
        self.assertEqual(
            dd.local_stamp("2026-10-17T06:29:41.123456789Z"),
            utc.astimezone().strftime("%H:%M:%S"),
        )
        self.assertEqual(dd.local_stamp("garbage-stamp-here!"), "garbage-stamp-here!"[11:19])

    def test_short_uptime(self):
        self.assertEqual(dd.short_uptime("Up About a minute"), "~1 min")
        self.assertEqual(dd.short_uptime("Up 5 minutes"), "5 min")
        self.assertEqual(dd.short_uptime("Up 3 hours (healthy)"), "3 hours")
        self.assertEqual(dd.short_uptime("Exited (0) 2 hours ago"), "-")


class PhaseTests(unittest.TestCase):
    def phase(self, logs, uptime=500, serving=None, name="web-core", state="running"):
        return dd.detect_phase(state, name, logs, uptime, serving)

    def test_stopped(self):
        self.assertEqual(self.phase("", state="exited"), "stopped")

    def test_non_dev_container_running(self):
        self.assertEqual(self.phase("compiled successfully", name="redis"), "running")

    def test_serving_wins(self):
        self.assertEqual(self.phase("error: boom", serving=True), "ready")

    def test_ready_logs_not_serving_is_starting(self):
        self.assertEqual(
            self.phase("rspack compiled successfully", serving=False), "starting"
        )

    def test_ready_logs_unknown_serving(self):
        self.assertEqual(self.phase("webpack compiled", serving=None), "ready")

    def test_error_without_later_success(self):
        self.assertEqual(self.phase("a\nerror: boom\nb"), "error")

    def test_error_then_success(self):
        self.assertEqual(
            self.phase("error: boom\nrspack compiled successfully"), "ready"
        )

    def test_compiling(self):
        self.assertEqual(self.phase("x\ncompiling...\n"), "compiling")

    def test_installing(self):
        self.assertEqual(self.phase("npm warn something odd"), "installing")
        self.assertEqual(self.phase("npm warn deprecated thing", uptime=10), "starting")

    def test_browser_error_ignored(self):
        self.assertEqual(self.phase("[browser] error: x", uptime=10), "starting")

    def test_ansi_stripped(self):
        self.assertEqual(self.phase("\x1b[32mcompiled successfully\x1b[0m"), "ready")

    def test_uptime_heuristic(self):
        for uptime, expected in (
            (10, "starting"), (60, "installing"), (200, "compiling"), (400, "starting"),
        ):
            with self.subTest(uptime=uptime):
                self.assertEqual(self.phase("nothing useful", uptime=uptime), expected)

    def test_is_dev_container(self):
        self.assertTrue(dd.is_dev_container("web-core"))
        self.assertFalse(dd.is_dev_container("redis"))

    def test_is_dev_container_needs_prefix_config(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_DOCKER_DEV_PREFIXES": "", "SB_DOCKER_DEV_PREFIXES": ""}):
            self.assertFalse(dd.is_dev_container("web-core"))
        with mock.patch.dict(os.environ, {"SB_AGENTS_DOCKER_DEV_PREFIXES": "a-, b-", "SB_DOCKER_DEV_PREFIXES": ""}):
            self.assertTrue(dd.is_dev_container("b-ui"))

    def test_sb_docker_dev_prefixes_wins_over_the_older_name(self):
        env = {"SB_DOCKER_DEV_PREFIXES": "x-", "SB_AGENTS_DOCKER_DEV_PREFIXES": "web-"}
        with mock.patch.dict(os.environ, env):
            self.assertTrue(dd.is_dev_container("x-ui"))
            self.assertFalse(dd.is_dev_container("web-core"))


class OrderingTests(unittest.TestCase):
    def setUp(self):
        self.cs = [
            make("beta"), make("Alpha"), make("gamma"),
            make("zeta", state="exited"), make("delta"),
        ]

    def names(self, key="name", desc=False, pins=()):
        return [c.name for c in dd.sort_containers(self.cs, key, desc, set(pins))]

    def test_pinned_then_running_then_name(self):
        self.assertEqual(
            self.names(pins=("gamma", "zeta")),
            ["gamma", "zeta", "Alpha", "beta", "delta"],
        )

    def test_descending_flips_within_groups(self):
        self.assertEqual(
            self.names(desc=True, pins=("gamma",)),
            ["gamma", "delta", "beta", "Alpha", "zeta"],
        )

    def test_numeric_key(self):
        cs = [make("a", cpu_pct=5.0), make("b", cpu_pct=None), make("c", cpu_pct=1.0)]
        self.assertEqual(
            [c.name for c in dd.sort_containers(cs, "cpu", False, set())],
            ["b", "c", "a"],
        )

    def test_filter(self):
        cs = [make("web-core"), make("redis"), make("web-root", state="exited")]
        names = lambda q: [c.name for c in dd.filter_containers(cs, q)]
        self.assertEqual(names(""), ["web-core", "redis", "web-root"])
        self.assertEqual(names("web"), ["web-core", "web-root"])
        self.assertEqual(names("web -root"), ["web-core"])
        self.assertEqual(names("exited"), ["web-root"])
        self.assertEqual(names("img running"), ["web-core", "redis"])
        self.assertEqual(names("-"), ["web-core", "redis", "web-root"])

    def test_totals(self):
        cs = [make("a", cpu_pct=1.0, mem_bytes=100, mem_limit=1000),
              make("b", cpu_pct=2.5, mem_bytes=300, mem_limit=1000),
              make("c", state="exited", cpu_pct=None, mem_bytes=None, mem_limit=None)]
        cpu, mem, pct = dd.totals(cs)
        self.assertEqual((cpu, mem), (3.5, 400))
        self.assertAlmostEqual(pct, 40.0)
        self.assertEqual(dd.totals([]), (0, 0, 0.0))


class FormatTests(unittest.TestCase):
    def width(self, segments):
        return sum(len(t) for t, _ in segments)

    def test_fits_widths(self):
        c = make("a-very-long-container-name-that-overflows-everything")
        for w in (40, 55, 60, 66, 70, 79, 80, 100, 160):
            with self.subTest(w=w):
                self.assertLessEqual(self.width(dd.format_container_row(c, w, True)), w)
                header = dd.format_container_header(w, "name")
                self.assertLessEqual(sum(len(t) for t, *_ in header), w)

    def test_drops_net_then_uptime(self):
        labels = lambda w: [c.column.label for c in dd.docker_layout(w)]
        self.assertIn("NET I/O", labels(100))
        self.assertNotIn("NET I/O", labels(75))
        self.assertIn("UPTIME", labels(75))
        self.assertNotIn("UPTIME", labels(60))
        for need in ("NAME", "STATE", "PHASE", "CPU%", "MEM"):
            self.assertIn(need, labels(60))

    def test_tones(self):
        tones = lambda c, **kw: [t for _, t in dd.format_container_row(c, 100, False, **kw)]
        running = make("web-core", phase="ready")
        self.assertIn("state.running", tones(running))
        self.assertIn("phase.ready", tones(running))
        self.assertIn("phase.busy", tones(make("m", phase="compiling")))
        self.assertIn("phase.error", tones(make("m", phase="error")))
        self.assertIn("phase.transition", tones(running, pending="restarting…"))
        stopped = tones(make("x", state="exited"))
        self.assertNotIn("state.running", stopped)
        self.assertEqual(set(stopped) - {"pin"}, {"muted"})
        self.assertEqual(dd.format_container_row(running, 100, True)[0], ("★ ", "pin"))

    def test_pending_replaces_phase(self):
        text = "".join(t for t, _ in dd.format_container_row(make("w"), 100, False, "stopping…"))
        self.assertIn("stopping…", text)

    def test_sort_key_at_x(self):
        cells = dd.docker_layout(100)
        by_id = {c.column.id: c for c in cells}
        self.assertEqual(dd.docker_sort_key_at_x(by_id["name"].x0 + 1, 100), "name")
        self.assertEqual(dd.docker_sort_key_at_x(by_id["cpu"].x0, 100), "cpu")
        self.assertIsNone(dd.docker_sort_key_at_x(0, 100))
        self.assertIsNone(dd.docker_sort_key_at_x(500, 100))

    def test_header_marks_active_column(self):
        text = "".join(t for t, *_ in dd.format_container_header(100, "cpu", True))
        self.assertIn("CPU%▼", text)
        self.assertNotIn("NAME▲", text)

    def test_plain(self):
        line = dd.format_container_plain(make("web"), True)
        self.assertTrue(line.startswith("★ web"))
        self.assertIn("running", line)

    def test_totals_line(self):
        self.assertIn("TOTAL", dd.format_totals([make("a")]))


def fake_docker(containers_state="running", port="3000", serving_rc=0,
                logs="rspack compiled successfully", stats_rc=0):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        verb = cmd[1]
        if verb == "ps":
            lines = [
                json.dumps({"ID": "aaa111", "Names": "web-core", "Image": "node",
                            "State": containers_state, "Status": "Up 10 minutes",
                            "Ports": "3000/tcp"}),
                json.dumps({"ID": "bbb222", "Names": "redis", "Image": "redis",
                            "State": "running", "Status": "Up 2 hours", "Ports": ""}),
                json.dumps({"ID": "ccc333", "Names": "old", "Image": "x",
                            "State": "exited", "Status": "Exited (0) 1 hour ago",
                            "Ports": ""}),
            ]
            return completed("\n".join(lines))
        if verb == "stats":
            stats = [
                json.dumps({"ID": "aaa111", "Name": "web-core", "CPUPerc": "12.50%",
                            "MemUsage": "100MiB / 2GiB", "MemPerc": "4.88%",
                            "NetIO": "1kB / 2kB", "PIDs": "9"}),
                json.dumps({"ID": "bbb222", "Name": "redis", "CPUPerc": "0.10%",
                            "MemUsage": "10MiB / 2GiB", "MemPerc": "0.49%",
                            "NetIO": "0B / 0B", "PIDs": "4"}),
            ]
            return completed("\n".join(stats), stats_rc)
        if verb == "logs":
            return completed("", 0, logs)
        if verb == "inspect":
            env = f"PATH=/bin\nDEV_SERVER_PORT={port}\n" if port else "PATH=/bin\n"
            return completed(env)
        if verb == "exec":
            return completed("", serving_rc)
        raise AssertionError(cmd)

    run.calls = calls
    return run


class FetchTests(unittest.TestCase):
    def test_builds_containers(self):
        run = fake_docker()
        dev_ports = {}
        snap = dd.fetch_snapshot(dev_ports, {}, True, run=run)
        self.assertEqual(snap.error, "")
        by_name = {c.name: c for c in snap.containers}
        core = by_name["web-core"]
        self.assertEqual(core.phase, "ready")
        self.assertIs(core.serving, True)
        self.assertEqual(core.cpu_pct, 12.5)
        self.assertEqual(core.mem_bytes, 100 << 20)
        self.assertEqual(core.uptime_secs, 600)
        self.assertEqual(by_name["redis"].phase, "running")
        self.assertIsNone(by_name["redis"].serving)
        self.assertEqual(by_name["old"].phase, "stopped")
        self.assertIsNone(by_name["old"].cpu_pct)
        self.assertEqual(snap.mem_limit, 2 << 30)
        self.assertEqual(dev_ports, {"aaa111": 3000})
        exec_calls = [c for c in run.calls if c[1] == "exec"]
        self.assertEqual(len(exec_calls), 1)
        self.assertIn("localhost:3000", exec_calls[0][-1])

    def test_not_serving_means_starting(self):
        snap = dd.fetch_snapshot({}, {}, True, run=fake_docker(serving_rc=1))
        core = next(c for c in snap.containers if c.name == "web-core")
        self.assertIs(core.serving, False)
        self.assertEqual(core.phase, "starting")

    def test_no_probe_carries_previous_serving(self):
        run = fake_docker(serving_rc=1)
        snap = dd.fetch_snapshot({}, {"aaa111": True}, False, run=run)
        core = next(c for c in snap.containers if c.name == "web-core")
        self.assertIs(core.serving, True)
        self.assertEqual(core.phase, "ready")
        self.assertFalse([c for c in run.calls if c[1] in ("exec", "inspect")])

    def test_dev_port_cached(self):
        run = fake_docker()
        dd.fetch_snapshot({"aaa111": 4000}, {}, True, run=run)
        self.assertFalse([c for c in run.calls if c[1] == "inspect"])
        self.assertIn("localhost:4000", [c for c in run.calls if c[1] == "exec"][0][-1])

    def test_no_dev_port_leaves_serving_unknown(self):
        snap = dd.fetch_snapshot({}, {}, True, run=fake_docker(port=""))
        core = next(c for c in snap.containers if c.name == "web-core")
        self.assertIsNone(core.serving)
        self.assertEqual(core.phase, "ready")

    def test_stats_failure_is_not_fatal(self):
        snap = dd.fetch_snapshot({}, {}, True, run=fake_docker(stats_rc=1))
        self.assertEqual(snap.error, "")
        self.assertEqual(len(snap.containers), 3)
        self.assertTrue(all(c.cpu_pct is None for c in snap.containers))
        self.assertEqual(snap.mem_limit, 0)

    def test_docker_missing(self):
        def run(cmd, **kw):
            raise FileNotFoundError(cmd[0])
        snap = dd.fetch_snapshot({}, {}, True, run=run)
        self.assertEqual(snap.containers, ())
        self.assertIn("docker not found", snap.error)

    def test_daemon_down(self):
        run = lambda cmd, **kw: completed("", 1, "Cannot connect to the Docker daemon")
        snap = dd.fetch_snapshot({}, {}, True, run=run)
        self.assertIn("daemon not reachable", snap.error)

    def test_timeout(self):
        def run(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 8)
        self.assertIn("not reachable", dd.fetch_snapshot({}, {}, True, run=run).error)


class ActionTests(unittest.TestCase):
    def test_action_argv(self):
        run = mock.Mock(return_value=completed())
        ok, msg = dd.container_action("restart", ["a", "b"], run=run)
        self.assertTrue(ok)
        self.assertEqual(msg, "Restarted 2 container(s)")
        self.assertEqual(run.call_args.args[0][1:], ["restart", "-t", "10", "a", "b"])
        dd.container_action("start", ["a"], run=run)
        self.assertEqual(run.call_args.args[0][1:], ["start", "a"])

    def test_action_failure(self):
        run = mock.Mock(return_value=completed("", 1, "Error: no such container: a\n"))
        ok, msg = dd.container_action("stop", ["a"], run=run)
        self.assertFalse(ok)
        self.assertIn("no such container", msg)

    def test_inspect_sections_masks_secrets(self):
        info = [{
            "Image": "sha256:abc", "Created": "2026-01-01T00:00:00Z",
            "Path": "node", "Args": ["server.js"],
            "Config": {"Image": "node:20", "Env": ["A_TOKEN=s3", "DB_PASSWORD=x", "MODE=dev"]},
            "State": {"Status": "running", "ExitCode": 0},
            "NetworkSettings": {
                "Ports": {"3000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "3001"}]},
                "Networks": {"bridge": {"IPAddress": "172.17.0.2"}},
            },
            "Mounts": [{"Type": "bind", "Source": "/a", "Destination": "/b"}],
        }]
        run = mock.Mock(return_value=completed(json.dumps(info)))
        sections = dict(dd.inspect_sections("abc", run=run))
        self.assertEqual(
            list(sections),
            ["Image", "State", "Command", "Ports", "Networks", "Mounts", "Env", "Created"],
        )
        self.assertIn("A_TOKEN=***", sections["Env"])
        self.assertIn("DB_PASSWORD=***", sections["Env"])
        self.assertIn("MODE=dev", sections["Env"])
        self.assertNotIn("s3", sections["Env"])
        self.assertIn("0.0.0.0:3001 → 3000/tcp", sections["Ports"])
        self.assertEqual(sections["Command"], "node server.js")

    def test_inspect_failure(self):
        run = mock.Mock(return_value=completed("", 1, "boom"))
        self.assertEqual(dd.inspect_sections("x", run=run)[0][0], "Error")


class ConfigTests(unittest.TestCase):
    def test_refresh_secs(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_DOCKER_REFRESH_SECS": ""}):
            self.assertEqual(dd.docker_refresh_secs(), 3)
        for raw, expected in (("0", 0), ("7", 7.0), ("bad", 3), ("-1", 0)):
            with self.subTest(raw=raw), mock.patch.dict(
                os.environ, {"SB_AGENTS_DOCKER_REFRESH_SECS": raw}
            ):
                self.assertEqual(dd.docker_refresh_secs(), expected)

    def test_pins_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "pins.json"
            with mock.patch.dict(os.environ, {"SB_AGENTS_DOCKER_PINS": str(path)}):
                self.assertEqual(dd.load_docker_pins(), [])
                self.assertTrue(dd.save_docker_pins({"web-core", "redis"}))
                self.assertEqual(json.loads(path.read_text()), ["redis", "web-core"])
                self.assertEqual(sorted(dd.load_docker_pins()), ["redis", "web-core"])
                path.write_text("not json")
                self.assertEqual(dd.load_docker_pins(), [])


if __name__ == "__main__":
    unittest.main()
