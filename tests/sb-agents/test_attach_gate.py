#!/usr/bin/env python3
"""Unit tests for the AttachGate state machine in scripts/sb-agents-attach.py.

The gate decides, byte-by-byte, whether claude's output should be forwarded
to the terminal, held (while we check if a left-arrow triggered the switch
to Claude's built-in agents view), flushed (false alarm — cursor movement),
or dropped entirely with a "bounce" (agents view detected — the supervisor
sends Esc + SIGTERM so claude exits and the sb-agents dashboard is
relaunched). Also covers DevinGate — the Devin-session counterpart that
reads the tmux pane on a left arrow (or, without tmux, probes the prompt
with Ctrl-L) and quits Devin with Ctrl-D when the idle placeholder shows —
and _terminate, the teardown helper.

Run directly:  python3 tests/sb-agents/test_attach_gate.py
"""

import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "attach", SCRIPTS_DIR / "sb-agents-attach.py"
)
attach = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(attach)

SIG = b"describe a task for a new session"
ALT_OFF = b"\x1b[?1049l"  # leave alternate screen: claude switching views


def actions_of(kind, actions):
    return [a for a in actions if a[0] == kind]


class StripAnsiTest(unittest.TestCase):
    def test_plain_text_unchanged(self):
        self.assertEqual(attach.strip_ansi(b"hello"), b"hello")

    def test_csi_sequences_removed(self):
        self.assertEqual(
            attach.strip_ansi(b"\x1b[31mred\x1b[0m plain \x1b[2J\x1b[1;5H"),
            b"red plain ",
        )

    def test_osc_sequences_removed(self):
        self.assertEqual(
            attach.strip_ansi(b"\x1b]0;title\x07text\x1b]8;;url\x1b\\link"),
            b"textlink",
        )

    def test_signature_survives_interleaved_sgr(self):
        mangled = (
            b"\x1b[2mdescribe a task"
            b"\x1b[0m\x1b[2m for a new session\x1b[0m"
        )
        self.assertIn(SIG, attach.strip_ansi(mangled))


class GatePassthroughTest(unittest.TestCase):
    def setUp(self):
        self.gate = attach.AttachGate()

    def test_output_forwarded_when_idle(self):
        actions = self.gate.on_output(b"normal output", now=1.0)
        self.assertEqual(actions, [("write", b"normal output")])

    def test_non_left_input_does_not_arm(self):
        self.gate.on_input(b"hello world", now=1.0)
        actions = self.gate.on_output(SIG, now=1.01)
        # Signature without a preceding LEFT is forwarded untouched
        # (e.g. a transcript that merely talks about the agents view).
        self.assertEqual(actions, [("write", SIG)])

    def test_up_down_right_arrows_do_not_arm(self):
        self.gate.on_input(b"\x1b[A\x1b[B\x1b[C", now=1.0)
        self.assertFalse(self.gate.holding)


class GateBounceTest(unittest.TestCase):
    def setUp(self):
        self.gate = attach.AttachGate()

    def test_left_arrow_arms_holding(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        self.assertTrue(self.gate.holding)

    def test_application_mode_left_arrow_arms(self):
        self.gate.on_input(b"\x1bOD", now=1.0)
        self.assertTrue(self.gate.holding)

    def test_held_output_not_written(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        actions = self.gate.on_output(b"partial frame", now=1.05)
        self.assertEqual(actions_of("write", actions), [])

    def test_signature_triggers_bounce_and_drops_buffer(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        actions = self.gate.on_output(
            b"\x1b[2J frame start " + SIG + b" frame end", now=1.2
        )
        self.assertEqual(actions_of("bounce", actions), [("bounce",)])
        self.assertEqual(actions_of("write", actions), [])
        self.assertFalse(self.gate.holding)

    def test_signature_split_across_chunks(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        a1 = self.gate.on_output(b"xx describe a task for", now=1.1)
        a2 = self.gate.on_output(b" a new session yy", now=1.2)
        self.assertEqual(actions_of("bounce", a1), [])
        self.assertEqual(actions_of("bounce", a2), [("bounce",)])

    def test_signature_with_ansi_interleaved(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        actions = self.gate.on_output(
            b"\x1b[2mdescribe a task\x1b[0m\x1b[2m for a new session\x1b[0m",
            now=1.1,
        )
        self.assertEqual(actions_of("bounce", actions), [("bounce",)])

    def test_alternate_signature_footer_matches(self):
        self.gate.on_input(b"\x1b[D", now=1.0)
        actions = self.gate.on_output(
            "enter to return · → to return · space to reply".encode(),
            now=1.1,
        )
        self.assertEqual(actions_of("bounce", actions), [("bounce",)])

    def test_late_signature_after_cap_flush_still_bounces(self):
        # Real-world case: claude takes ~700ms to build the agents list.
        # Even if the hold already flushed, a signature inside the armed
        # scan window must still bounce (the frame flashes briefly).
        gate = attach.AttachGate(hold_cap_s=0.5, scan_s=3.0)
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_output(b"some big output " * 100, now=1.1)
        gate.on_tick(now=2.0)  # hold cap expired -> flush
        actions = gate.on_output(SIG, now=2.1)
        self.assertEqual(actions_of("bounce", actions), [("bounce",)])

    def test_signature_after_scan_window_is_forwarded(self):
        gate = attach.AttachGate(scan_s=3.0)
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_tick(now=4.5)  # scan window expired
        actions = gate.on_output(SIG, now=4.6)
        self.assertEqual(actions_of("bounce", actions), [])
        self.assertEqual(actions_of("write", actions), [("write", SIG)])

    def test_signature_split_across_trickle_flush_still_bounces(self):
        # The scan buffer spans hold flushes, so a signature broken across
        # a flush boundary is still detected.
        gate = attach.AttachGate(quiet_flush_s=0.1, quiet_max_bytes=64)
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_output(b"describe a task", now=1.05)
        gate.on_tick(now=1.3)  # tiny + quiet -> trickle flush
        actions = gate.on_output(b" for a new session", now=1.5)
        self.assertEqual(actions_of("bounce", actions), [("bounce",)])


class GateViewSwitchMarkerTest(unittest.TestCase):
    """The raw leave-alt-screen sequence bounces long before the frame text."""

    def test_marker_triggers_bounce_immediately(self):
        gate = attach.AttachGate()
        gate.on_input(b"\x1b[D", 0.0)
        # First ~98 bytes real claude emits after the key: mode resets and
        # the alt-screen exit, no readable text at all.
        chunk = b"\x1b[?2026l\x1b[?1004l\x1b[?25h\x1b[0m\x1b7\x1b[r\x1b8" + ALT_OFF + b"\x1b[>4m"
        self.assertEqual(gate.on_output(chunk, 0.003), [("bounce",)])
        self.assertTrue(gate.bounced)
        self.assertEqual(gate.held, b"")
        self.assertFalse(gate.holding)

    def test_marker_split_across_chunks(self):
        gate = attach.AttachGate()
        gate.on_input(b"\x1b[D", 0.0)
        self.assertEqual(gate.on_output(b"\x1b[?2026l\x1b[?10", 0.002), [])
        self.assertEqual(gate.on_output(b"49l\x1b[>4m", 0.004), [("bounce",)])

    def test_marker_ignored_when_not_armed(self):
        gate = attach.AttachGate()
        data = b"text" + ALT_OFF
        self.assertEqual(gate.on_output(data, 1.0), [("write", data)])
        self.assertFalse(gate.bounced)

    def test_marker_after_scan_window_is_forwarded(self):
        gate = attach.AttachGate(scan_s=3.0)
        gate.on_input(b"\x1b[D", 0.0)
        self.assertEqual(gate.on_output(ALT_OFF, 3.5), [("write", ALT_OFF)])
        self.assertFalse(gate.bounced)

    def test_enter_alt_screen_alone_does_not_bounce(self):
        gate = attach.AttachGate()
        gate.on_input(b"\x1b[D", 0.0)
        self.assertEqual(gate.on_output(b"\x1b[?1049h\x1b[2J", 0.01), [])
        self.assertFalse(gate.bounced)

    def test_cursor_move_echo_does_not_bounce(self):
        gate = attach.AttachGate()
        gate.on_input(b"\x1b[D", 0.0)
        self.assertEqual(gate.on_output(b"\x1b[1D", 0.01), [])
        self.assertFalse(gate.bounced)


class GateFlushTest(unittest.TestCase):
    def test_quiet_small_output_flushes_early(self):
        gate = attach.AttachGate(
            quiet_flush_s=0.15, quiet_max_bytes=512, scan_s=3.0
        )
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_output(b"\x1b[1D", now=1.02)  # tiny cursor-move echo
        actions = gate.on_tick(now=1.05)
        self.assertEqual(actions, [])  # still within quiet window
        actions = gate.on_tick(now=1.25)  # quiet period elapsed
        self.assertEqual(actions, [("write", b"\x1b[1D")])
        # Still armed: the scan window outlives trickle flushes.
        self.assertTrue(gate.holding)
        gate.on_tick(now=4.5)  # scan window expired -> disarm
        self.assertFalse(gate.holding)

    def test_large_output_without_signature_flushes_at_cap(self):
        gate = attach.AttachGate(hold_cap_s=1.5)
        gate.on_input(b"\x1b[D", now=1.0)
        big = b"x" * 8192
        gate.on_output(big, now=1.1)
        actions = gate.on_tick(now=1.4)
        self.assertEqual(actions, [])  # big output -> no quiet flush
        actions = gate.on_tick(now=2.6)  # cap expired
        self.assertEqual(actions, [("write", big)])

    def test_new_left_press_extends_hold(self):
        gate = attach.AttachGate(hold_cap_s=1.0)
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_output(b"y" * 8192, now=1.1)
        gate.on_input(b"\x1b[D", now=1.8)
        actions = gate.on_tick(now=2.1)  # 1.0s past first press, not second
        self.assertEqual(actions, [])
        self.assertTrue(gate.holding)

    def test_flush_preserves_byte_order_across_chunks(self):
        gate = attach.AttachGate(hold_cap_s=0.2)
        gate.on_input(b"\x1b[D", now=1.0)
        gate.on_output(b"one ", now=1.01)
        gate.on_output(b"two ", now=1.02)
        actions = gate.on_tick(now=1.3)
        self.assertEqual(actions, [("write", b"one two ")])


class GateMemoryTest(unittest.TestCase):
    def test_idle_scan_buffer_is_bounded(self):
        gate = attach.AttachGate()
        for i in range(200):
            gate.on_output(b"z" * 4096, now=float(i))
        self.assertLessEqual(len(gate.held), 1_048_576)


PH = attach.DEVIN_IDLE_PLACEHOLDER
BUSY_PH = b"Guide Devin while it works"
PROBE = attach.DEVIN_PROBE
LEFT = b"\x1b[D"


class DevinGateIdleTest(unittest.TestCase):
    """No left arrow: everything passes straight through in both directions."""

    def setUp(self):
        self.gate = attach.DevinGate()

    def test_output_forwarded_when_idle(self):
        self.assertEqual(self.gate.on_output(b"frame", 1.0), [("write", b"frame")])

    def test_input_forwarded_when_idle(self):
        self.assertEqual(self.gate.on_input(b"hello", 1.0), [("send", b"hello")])
        self.assertFalse(self.gate.probing)

    def test_placeholder_without_left_is_forwarded(self):
        # Startup and every "prompt became empty" repaint paint the
        # placeholder; without a ← that must never quit.
        actions = self.gate.on_output(b"\xe2\x9d\xad " + PH, 1.0)
        self.assertEqual(actions, [("write", b"\xe2\x9d\xad " + PH)])
        self.assertFalse(self.gate.quit)

    def test_other_arrows_do_not_probe(self):
        self.assertEqual(
            self.gate.on_input(b"\x1b[A\x1b[B\x1b[C", 1.0),
            [("send", b"\x1b[A\x1b[B\x1b[C")],
        )
        self.assertFalse(self.gate.probing)


class DevinGateDetachTest(unittest.TestCase):
    BUSY = b"Guide Devin while it works"

    def _busy_redraw(self):
        return b"\x1b[2m\xe2\x9d\xad \x1b[0m\x1b[2m" + self.BUSY + b"\x1b[0m"

    def test_busy_placeholder_detaches_after_writing_held(self):
        gate = attach.DevinGate(detach=True)
        gate.on_input(LEFT, 1.0)
        self.assertEqual(gate.on_output(b"\x1b[?2026h", 1.005), [])
        redraw = self._busy_redraw()
        actions = gate.on_output(redraw, 1.007)
        self.assertEqual(
            actions, [("write", b"\x1b[?2026h" + redraw), ("detach",)]
        )
        self.assertFalse(gate.probing)
        self.assertFalse(gate.quit)
        self.assertEqual(gate.held, b"")
        self.assertEqual(gate.pending_input, b"")
        self.assertEqual(gate.on_tick(1.5), [])

    def test_queued_screen_detaches_or_forwards(self):
        queued = screen("\u276d " + attach.DEVIN_QUEUED_PLACEHOLDER.decode())
        gate = attach.DevinGate(detach=True, screen=lambda: queued)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("detach",)])
        gate = attach.DevinGate(detach=False, screen=lambda: queued)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", LEFT)])

    def test_queued_placeholder_in_probe_redraw_detaches(self):
        gate = attach.DevinGate(detach=True)
        gate.on_input(LEFT, 1.0)
        redraw = b"\x1b[2m\xe2\x9d\xad " + attach.DEVIN_QUEUED_PLACEHOLDER
        self.assertEqual(gate.on_output(redraw, 1.007),
                         [("write", redraw), ("detach",)])

    def test_detach_off_releases_busy_redraw_and_forwards_left(self):
        gate = attach.DevinGate(detach=False, quiet_s=0.08)
        gate.on_input(LEFT, 1.0)
        redraw = self._busy_redraw()
        self.assertEqual(gate.on_output(redraw, 1.007), [])
        self.assertEqual(
            gate.on_tick(1.1), [("write", redraw), ("send", LEFT)]
        )

    def test_gate_keeps_working_after_a_detach(self):
        gate = attach.DevinGate(detach=True)
        gate.on_input(LEFT, 1.0)
        gate.on_output(self._busy_redraw(), 1.007)
        self.assertEqual(gate.on_input(LEFT, 5.0), [("send", PROBE)])
        self.assertTrue(gate.probing)
        self.assertEqual(
            gate.on_output(b"\x1b[2m" + PH + b"\x1b[0m", 5.01), [("quit",)]
        )
        self.assertTrue(gate.quit)

    def test_idle_placeholder_still_quits_with_detach_on(self):
        gate = attach.DevinGate(detach=True)
        gate.on_input(LEFT, 1.0)
        self.assertEqual(gate.on_output(PH, 1.01), [("quit",)])

    def test_text_in_prompt_still_forwards_with_detach_on(self):
        gate = attach.DevinGate(detach=True, quiet_s=0.08)
        gate.on_input(LEFT, 1.0)
        gate.on_output(b"REDRAW hi", 1.01)
        self.assertEqual(
            gate.on_tick(1.2), [("write", b"REDRAW hi"), ("send", LEFT)]
        )


class DevinGateSharedTest(unittest.TestCase):
    REDRAW = b"\x1b[2m\xe2\x9d\xad \x1b[0m\x1b[2m" + PH + b"\x1b[0m"

    def test_idle_placeholder_detaches_when_shared(self):
        gate = attach.DevinGate(detach=True, shared=lambda: True)
        gate.on_input(LEFT, 1.0)
        self.assertEqual(gate.on_output(b"\x1b[?2026h", 1.005), [])
        self.assertEqual(
            gate.on_output(self.REDRAW, 1.007),
            [("write", b"\x1b[?2026h" + self.REDRAW), ("detach",)],
        )
        self.assertFalse(gate.quit)
        self.assertFalse(gate.probing)
        self.assertEqual(gate.held, b"")
        self.assertEqual(gate.pending_input, b"")

    def test_idle_placeholder_quits_when_not_shared(self):
        gate = attach.DevinGate(detach=True, shared=lambda: False)
        gate.on_input(LEFT, 1.0)
        self.assertEqual(gate.on_output(self.REDRAW, 1.007), [("quit",)])
        self.assertTrue(gate.quit)

    def test_shared_ignored_without_detach(self):
        gate = attach.DevinGate(detach=False, shared=lambda: True)
        gate.on_input(LEFT, 1.0)
        self.assertEqual(gate.on_output(self.REDRAW, 1.007), [("quit",)])

    def test_shared_is_only_consulted_on_idle_placeholder(self):
        calls = []
        gate = attach.DevinGate(
            detach=True, quiet_s=0.08, shared=lambda: calls.append(1) or True
        )
        gate.on_input(LEFT, 1.0)
        busy = b"\x1b[2m" + BUSY_PH + b"\x1b[0m"
        self.assertEqual(
            gate.on_output(busy, 1.007), [("write", busy), ("detach",)]
        )
        self.assertEqual(len(calls), 0)

        gate.on_input(LEFT, 2.0)
        gate.on_output(b"REDRAW hi", 2.01)
        self.assertEqual(
            gate.on_tick(2.2), [("write", b"REDRAW hi"), ("send", LEFT)]
        )
        self.assertEqual(len(calls), 0)

        gate.on_input(LEFT, 3.0)
        gate.on_output(self.REDRAW, 3.01)
        self.assertEqual(len(calls), 1)

    def test_gate_keeps_working_after_shared_detach(self):
        state = {"shared": True}
        gate = attach.DevinGate(detach=True, shared=lambda: state["shared"])
        gate.on_input(LEFT, 1.0)
        gate.on_output(self.REDRAW, 1.007)
        state["shared"] = False
        self.assertEqual(gate.on_input(LEFT, 5.0), [("send", PROBE)])
        self.assertTrue(gate.probing)
        self.assertEqual(gate.on_output(self.REDRAW, 5.01), [("quit",)])
        self.assertTrue(gate.quit)


class PickClientTest(unittest.TestCase):
    def test_focused_client_wins_over_newer_activity(self):
        clients = [(False, 200, "/dev/ttys1"), (True, 100, "/dev/ttys2")]
        self.assertEqual(attach._pick_client(clients), "/dev/ttys2")

    def test_latest_activity_wins_without_focus(self):
        clients = [(False, 100, "a"), (False, 300, "b"), (False, 200, "c")]
        self.assertEqual(attach._pick_client(clients), "b")

    def test_single_client(self):
        self.assertEqual(attach._pick_client([(False, 5, "only")]), "only")


class DetachTargetTest(unittest.TestCase):
    CLIENTS = [(True, 900, "/dev/ttys1"), (False, 100, "/dev/ttys2")]

    def test_recorded_client_wins_over_focus_and_activity(self):
        self.assertEqual(
            attach._detach_target("/dev/ttys2", self.CLIENTS), "/dev/ttys2"
        )

    def test_empty_record_falls_back(self):
        self.assertEqual(
            attach._detach_target("", self.CLIENTS), attach._pick_client(self.CLIENTS)
        )

    def test_stale_record_falls_back(self):
        self.assertEqual(
            attach._detach_target("/dev/gone", self.CLIENTS),
            attach._pick_client(self.CLIENTS),
        )

    def test_bind_argv_uses_literal_escaped_separator(self):
        self.assertIn("\\;", attach.LAST_CLIENT_BIND)
        self.assertEqual(attach.LAST_CLIENT_BIND[-2:], ["send-keys", "Left"])


class DevinGateProbeTest(unittest.TestCase):
    def setUp(self):
        self.gate = attach.DevinGate(probe_s=0.4, quiet_s=0.08)

    def test_left_sends_probe_and_defers_the_key(self):
        actions = self.gate.on_input(LEFT, 1.0)
        self.assertEqual(actions, [("send", PROBE)])
        self.assertTrue(self.gate.probing)
        self.assertEqual(self.gate.pending_input, LEFT)

    def test_application_mode_left_probes(self):
        self.assertEqual(self.gate.on_input(b"\x1bOD", 1.0), [("send", PROBE)])
        self.assertTrue(self.gate.probing)

    def test_bytes_before_left_are_sent_first(self):
        actions = self.gate.on_input(b"ab" + LEFT + b"cd", 1.0)
        self.assertEqual(actions, [("send", b"ab"), ("send", PROBE)])
        self.assertEqual(self.gate.pending_input, LEFT + b"cd")

    def test_output_held_while_probing(self):
        self.gate.on_input(LEFT, 1.0)
        self.assertEqual(self.gate.on_output(b"\x1b[?2026h", 1.01), [])
        self.assertEqual(self.gate.held, b"\x1b[?2026h")

    def test_placeholder_in_redraw_quits_and_drops_everything(self):
        self.gate.on_input(LEFT, 1.0)
        self.gate.on_output(b"\x1b[?2026h\x1b[5;1H", 1.005)
        redraw = b"\x1b[2m\xe2\x9d\xad \x1b[0m\x1b[2m" + PH + b"\x1b[0m\x1b[?2026l"
        actions = self.gate.on_output(redraw, 1.007)
        self.assertEqual(actions, [("quit",)])
        self.assertTrue(self.gate.quit)
        self.assertFalse(self.gate.probing)
        self.assertEqual(self.gate.held, b"")
        self.assertEqual(self.gate.pending_input, b"")
        # Nothing further is sent to the child or the terminal by the gate.
        self.assertEqual(self.gate.on_tick(1.5), [])

    def test_placeholder_split_across_chunks_quits(self):
        self.gate.on_input(LEFT, 1.0)
        half = len(PH) // 2
        self.assertEqual(self.gate.on_output(PH[:half], 1.005), [])
        self.assertEqual(self.gate.on_output(PH[half:], 1.007), [("quit",)])

    def test_redraw_with_typed_text_is_released_after_quiet(self):
        self.gate.on_input(LEFT, 1.0)
        redraw = b"\xe2\x9d\xad abc\x1b[?2026l"
        self.assertEqual(self.gate.on_output(redraw, 1.007), [])
        self.assertEqual(self.gate.on_tick(1.05), [])  # still quiet-waiting
        actions = self.gate.on_tick(1.1)  # > quiet_s since last output
        self.assertEqual(actions, [("write", redraw), ("send", LEFT)])
        self.assertFalse(self.gate.probing)
        self.assertFalse(self.gate.quit)

    def test_busy_placeholder_does_not_quit(self):
        self.gate.on_input(LEFT, 1.0)
        redraw = b"\xe2\x9d\xad " + BUSY_PH
        self.assertEqual(self.gate.on_output(redraw, 1.007), [])
        actions = self.gate.on_tick(1.2)
        self.assertEqual(actions, [("write", redraw), ("send", LEFT)])
        self.assertFalse(self.gate.quit)

    def test_input_typed_during_probe_is_forwarded_in_order(self):
        self.gate.on_input(LEFT, 1.0)
        self.assertEqual(self.gate.on_input(b"xy", 1.002), [])
        self.gate.on_output(b"\xe2\x9d\xad abc", 1.007)
        actions = self.gate.on_tick(1.2)
        self.assertEqual(actions, [("write", b"\xe2\x9d\xad abc"), ("send", LEFT + b"xy")])

    def test_no_redraw_at_all_releases_at_cap(self):
        self.gate.on_input(LEFT, 1.0)
        self.assertEqual(self.gate.on_tick(1.3), [])
        self.assertEqual(self.gate.on_tick(1.45), [("send", LEFT)])
        self.assertFalse(self.gate.probing)

    def test_quiet_release_needs_some_output_first(self):
        # Silence right after the probe is not "redraw finished"; wait for
        # the redraw (or the cap), otherwise a slow repaint would be
        # released and then painted un-held, defeating the hold.
        self.gate.on_input(LEFT, 1.0)
        self.assertEqual(self.gate.on_tick(1.2), [])
        self.assertTrue(self.gate.probing)

    def test_oversized_hold_is_released(self):
        gate = attach.DevinGate(max_held_bytes=1024)
        gate.on_input(LEFT, 1.0)
        actions = gate.on_output(b"z" * 2048, 1.01)
        self.assertEqual(actions, [("write", b"z" * 2048), ("send", LEFT)])
        self.assertFalse(gate.probing)

    def test_second_left_during_probe_is_deferred_not_reprobed(self):
        self.gate.on_input(LEFT, 1.0)
        self.assertEqual(self.gate.on_input(LEFT, 1.01), [])
        self.assertEqual(self.gate.pending_input, LEFT + LEFT)


def _spawn(code):
    """Fork a python child running `code`; returns (pid, read_fd)."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - child
        os.close(r)
        os.dup2(w, 1)
        os.execv(sys.executable, [sys.executable, "-c", code])
    os.close(w)
    return pid, r


def _reaped(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True
    return False


IDLE_LINE = "\u276d " + PH.decode()
BUSY_LINE = "\u276d " + BUSY_PH.decode()
FOOTER = "Fusion \u00b7 Claude Fable 5.1\n"


def screen(*lines):
    return "\n".join(lines) + "\n" + FOOTER


class DevinPromptStateTest(unittest.TestCase):
    """devin_prompt_state reads the prompt line off a captured pane."""

    def test_idle_placeholder(self):
        self.assertEqual(attach.devin_prompt_state(screen("hi", IDLE_LINE)), "idle")

    def test_busy_placeholder(self):
        self.assertEqual(attach.devin_prompt_state(screen("hi", BUSY_LINE)), "busy")

    def test_queued_placeholder_is_busy(self):
        line = "\u276d " + attach.DEVIN_QUEUED_PLACEHOLDER.decode()
        self.assertEqual(attach.devin_prompt_state(screen("hi", line)), "busy")

    def test_truncated_queued_placeholder_is_busy(self):
        line = "\u276d Press Enter to send queu"
        self.assertEqual(attach.devin_prompt_state(screen("hi", line)), "busy")

    def test_typed_text(self):
        self.assertEqual(
            attach.devin_prompt_state(screen("hi", "\u276d hello world")), "text")

    def test_no_prompt_line(self):
        self.assertIsNone(attach.devin_prompt_state(screen("just", "text")))

    def test_last_prompt_line_wins_over_quoted_placeholder(self):
        # The conversation above the input box may quote the placeholder.
        text = screen("earlier: " + IDLE_LINE, IDLE_LINE, "\u276d typed")
        self.assertEqual(attach.devin_prompt_state(text), "text")
        text = screen("\u276d old prompt echoed", IDLE_LINE)
        self.assertEqual(attach.devin_prompt_state(text), "idle")

    def test_truncated_placeholder_on_narrow_pane(self):
        text = screen("\u276d " + PH.decode()[:30])
        self.assertEqual(attach.devin_prompt_state(text), "idle")

    def test_short_prefix_of_placeholder_is_text(self):
        self.assertEqual(attach.devin_prompt_state(screen("\u276d Ask")), "text")

    def test_indented_prompt_line(self):
        self.assertEqual(attach.devin_prompt_state(screen("  " + IDLE_LINE)), "idle")

    def test_bytes_placeholders_accepted(self):
        self.assertEqual(
            attach.devin_prompt_state(screen(IDLE_LINE), idle=PH, busy=BUSY_PH),
            "idle")


class DevinGateScreenTest(unittest.TestCase):
    """With a screen reader (tmux capture-pane) a ← is settled on the spot:
    no Ctrl-L probe, nothing held, nothing wiped."""

    def _gate(self, text, **kw):
        self.reads = 0

        def read():
            self.reads += 1
            return text
        return attach.DevinGate(screen=read, **kw)

    def test_idle_screen_quits_without_probing(self):
        gate = self._gate(screen("conversation", IDLE_LINE))
        self.assertEqual(gate.on_input(LEFT, 1.0), [("quit",)])
        self.assertTrue(gate.quit)
        self.assertFalse(gate.probing)
        self.assertEqual(self.reads, 1)
        self.assertEqual(gate.on_input(b"x", 1.1), [])  # quitting: input dropped

    def test_text_screen_forwards_left_unchanged(self):
        gate = self._gate(screen("conversation", "\u276d hello"))
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", LEFT)])
        self.assertFalse(gate.probing)
        self.assertFalse(gate.quit)
        # Nothing is held: Devin's output keeps flowing to the terminal.
        self.assertEqual(gate.on_output(b"\x1b[1D", 1.01), [("write", b"\x1b[1D")])
        self.assertEqual(gate.on_tick(2.0), [])

    def test_bytes_after_left_are_forwarded_with_it(self):
        gate = self._gate(screen("\u276d hello"))
        self.assertEqual(gate.on_input(LEFT + b"cd", 1.0), [("send", LEFT + b"cd")])

    def test_application_mode_left_is_settled_too(self):
        gate = self._gate(screen(IDLE_LINE))
        self.assertEqual(gate.on_input(b"\x1bOD", 1.0), [("quit",)])

    def test_busy_screen_detaches_when_detach_on(self):
        gate = self._gate(screen(BUSY_LINE), detach=True)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("detach",)])
        self.assertFalse(gate.quit)
        self.assertFalse(gate.probing)
        # Gate stays usable after the detach.
        self.assertEqual(gate.on_input(b"x", 1.1), [("send", b"x")])

    def test_busy_screen_forwards_left_without_detach(self):
        gate = self._gate(screen(BUSY_LINE))
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", LEFT)])

    def test_idle_screen_detaches_when_shared(self):
        gate = self._gate(screen(IDLE_LINE), detach=True, shared=lambda: True)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("detach",)])
        self.assertFalse(gate.quit)

    def test_idle_screen_quits_when_not_shared(self):
        gate = self._gate(screen(IDLE_LINE), detach=True, shared=lambda: False)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("quit",)])

    def test_no_prompt_line_forwards_left(self):
        gate = self._gate(screen("a dialog", "with no prompt"))
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", LEFT)])
        self.assertFalse(gate.probing)

    def test_typed_bytes_before_left_skip_the_screen(self):
        # The screen predates those keystrokes; the prompt is non-empty now.
        gate = self._gate(screen(IDLE_LINE))
        self.assertEqual(gate.on_input(b"ab" + LEFT, 1.0), [("send", b"ab" + LEFT)])
        self.assertEqual(self.reads, 0)
        self.assertFalse(gate.quit)

    def test_unreadable_screen_falls_back_to_probe(self):
        gate = attach.DevinGate(screen=lambda: None)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", PROBE)])
        self.assertTrue(gate.probing)
        self.assertEqual(gate.pending_input, LEFT)

    def test_screen_error_falls_back_to_probe(self):
        def boom():
            raise OSError("tmux gone")
        gate = attach.DevinGate(screen=boom)
        self.assertEqual(gate.on_input(LEFT, 1.0), [("send", PROBE)])
        self.assertTrue(gate.probing)

    def test_other_keys_never_read_the_screen(self):
        gate = self._gate(screen(IDLE_LINE))
        self.assertEqual(gate.on_input(b"abc\x1b[A", 1.0), [("send", b"abc\x1b[A")])
        self.assertEqual(self.reads, 0)


class ClearRestoreKeysTest(unittest.TestCase):
    def test_clear_keys_scale_with_newlines(self):
        self.assertEqual(
            attach.clear_keys("one\ntwo"),
            b"\x15\x7f" * 3 + b"\x0b\x1b[3~" * 3,
        )


def _paste(body):
    return b"\x1b[200~" + body + b"\x1b[201~"


NL = b"\x0a"


class PasteChunksTest(unittest.TestCase):
    def test_two_lines_one_paste(self):
        self.assertEqual(attach.paste_chunks("a\nb"), [_paste(b"a\nb")])

    def test_many_lines_are_grouped_by_ten(self):
        chunks = attach.paste_chunks("\n".join("x" * 1 for _ in range(25)))
        ten = b"\n".join([b"x"] * 10)
        self.assertEqual(chunks, [
            _paste(ten), NL + _paste(ten), NL + _paste(b"\n".join([b"x"] * 5))])

    def test_empty_line_is_a_separator_only(self):
        self.assertEqual(attach.paste_chunks("a\n\nb"),
                         [_paste(b"a"), NL, NL + _paste(b"b")])

    def test_long_line_is_split_without_newlines_between_pieces(self):
        chunks = attach.paste_chunks("y" * 4500)
        self.assertEqual(chunks, [_paste(b"y" * 2000), _paste(b"y" * 2000),
                                  _paste(b"y" * 500)])

    def test_non_ascii_is_utf8(self):
        self.assertEqual(attach.paste_chunks("h\u00e9llo \u2713"),
                         [_paste("h\u00e9llo \u2713".encode("utf-8"))])

    def test_empty_and_trailing_newline(self):
        self.assertEqual(attach.paste_chunks(""), [])
        self.assertEqual(attach.paste_chunks("a\n"), [_paste(b"a"), NL])


class DevinChildEnvTest(unittest.TestCase):
    def test_visual_wins_over_editor(self):
        env = attach.devin_child_env("/d", {"VISUAL": "code -w", "EDITOR": "nano"})
        self.assertEqual(env["SB_AGENTS_REAL_EDITOR"], "code -w")

    def test_editor_when_visual_unset(self):
        env = attach.devin_child_env("/d", {"EDITOR": "nano"})
        self.assertEqual(env["SB_AGENTS_REAL_EDITOR"], "nano")

    def test_vi_when_neither(self):
        self.assertEqual(attach.devin_child_env("/d", {})["SB_AGENTS_REAL_EDITOR"], "vi")

    def test_visual_and_editor_point_at_wrapper(self):
        env = attach.devin_child_env("/d", {})
        self.assertEqual(env["VISUAL"], attach.STASH_EDITOR_SCRIPT)
        self.assertEqual(env["EDITOR"], attach.STASH_EDITOR_SCRIPT)
        self.assertEqual(env["SB_AGENTS_STASH_DIR"], "/d")

    def test_stash_enabled_toggle(self):
        self.assertFalse(attach.stash_enabled({"SB_AGENTS_DEVIN_STASH": "0"}))
        self.assertTrue(attach.stash_enabled({}))


CLEAR_SCREEN = b"\x1b[2J\x1b[1;1H"


class DevinGateStashTest(unittest.TestCase):
    TEXT_SCREEN = screen("\u276d draft text")
    DRAFT = "line one\nline two"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name
        self.gate = attach.DevinGate(
            screen=lambda: self.TEXT_SCREEN, stash_dir=self.dir)

    def _path(self, name):
        return os.path.join(self.dir, name)

    def _start(self):
        return self.gate.on_input(b"\x13", 1.0)

    def test_ctrl_s_with_text_requests_editor(self):
        self.assertEqual(self._start(), [("send", b"\x07")])
        self.assertTrue(os.path.exists(self._path("request")))
        self.assertTrue(self.gate.stashing)

    def test_bytes_before_ctrl_s_skip_the_screen(self):
        def boom():
            raise AssertionError("screen consulted")
        self.gate.screen = boom
        self.assertEqual(
            self.gate.on_input(b"ab\x13", 1.0),
            [("send", b"ab"), ("send", b"\x07")],
        )

    def test_input_while_stashing_is_queued(self):
        self._start()
        self.assertEqual(self.gate.on_input(b"zz", 1.1), [])
        self.assertEqual(self.gate.stash_pending, b"zz")

    def test_left_while_stashing_is_queued(self):
        self._start()
        self.assertEqual(self.gate.on_input(LEFT, 1.1), [])
        self.assertFalse(self.gate.quit)

    def test_tick_collects_stash_clears_then_releases_after_settle(self):
        self._start()
        self.gate.on_input(b"zz", 1.1)
        self.gate.on_output(CLEAR_SCREEN, 1.15)
        with open(self._path("stash"), "w", encoding="utf-8") as fh:
            fh.write(self.DRAFT)
        self.assertEqual(
            self.gate.on_tick(1.2), [("send", attach.clear_keys(self.DRAFT))])
        self.assertTrue(self.gate.stashing)
        self.assertFalse(os.path.exists(self._path("stash")))
        self.assertEqual(self.gate.stash, self.DRAFT)
        self.gate.on_output(b"repaint", 1.25)
        self.assertEqual(self.gate.on_tick(1.30), [])
        self.assertEqual(
            self.gate.on_tick(1.34),
            [("write", CLEAR_SCREEN + b"repaint"), ("send", b"zz")],
        )
        self.assertFalse(self.gate.stashing)
        self.assertEqual(self.gate.stash_held, b"")

    def test_settle_cap_releases_without_output(self):
        self._start()
        self.gate.on_input(b"zz", 1.1)
        with open(self._path("stash"), "w", encoding="utf-8") as fh:
            fh.write(self.DRAFT)
        self.gate.on_tick(1.2)
        self.assertEqual(self.gate.on_tick(2.1), [])
        self.assertEqual(self.gate.on_tick(2.25), [("send", b"zz")])
        self.assertFalse(self.gate.stashing)

    def test_timeout_releases_held_output(self):
        self._start()
        self.gate.on_output(b"x", 1.1)
        self.gate.on_input(b"zz", 1.2)
        self.assertEqual(
            self.gate.on_tick(4.1), [("write", b"x"), ("send", b"zz")])
        self.assertFalse(os.path.exists(self._path("request")))
        self.assertIsNone(self.gate.stash)

    def test_oversized_hold_during_stash_is_flushed(self):
        gate = attach.DevinGate(screen=lambda: self.TEXT_SCREEN,
                                stash_dir=self.dir, max_held_bytes=4)
        gate.on_input(b"\x13", 1.0)
        self.assertEqual(gate.on_output(b"12345", 1.1), [("write", b"12345")])
        self.assertTrue(gate.stashing)
        self.assertEqual(gate.stash_held, b"")

    def test_tick_waits_before_timeout(self):
        self._start()
        self.assertEqual(self.gate.on_tick(2.0), [])
        self.assertTrue(self.gate.stashing)

    def test_timeout_releases_pending_and_removes_request(self):
        self._start()
        self.gate.on_input(b"zz", 1.1)
        self.assertEqual(self.gate.on_tick(1.0 + 3.1), [("send", b"zz")])
        self.assertFalse(os.path.exists(self._path("request")))
        self.assertIsNone(self.gate.stash)
        self.assertFalse(self.gate.stashing)

    def test_empty_stash_file_sends_no_clear(self):
        self._start()
        self.gate.on_output(b"x", 1.1)
        self.gate.on_input(b"zz", 1.1)
        open(self._path("stash"), "w").close()
        self.assertEqual(
            self.gate.on_tick(1.2), [("write", b"x"), ("send", b"zz")])
        self.assertIsNone(self.gate.stash)

    def test_ctrl_s_restores_on_idle_and_busy_screens(self):
        for line in (IDLE_LINE, BUSY_LINE):
            gate = attach.DevinGate(
                screen=lambda line=line: screen(line), stash_dir=self.dir)
            gate.stash = "x\ny"
            self.assertEqual(gate.on_input(b"\x13", 1.0), [])
            self.assertEqual(list(gate.typing), attach.paste_chunks("x\ny"))
            self.assertIsNone(gate.stash)

    def test_ctrl_s_on_empty_prompt_without_stash_is_forwarded(self):
        self.gate.screen = lambda: screen(IDLE_LINE)
        self.assertEqual(self._start(), [("send", b"\x13")])
        self.assertFalse(self.gate.stashing)

    def test_ctrl_s_with_unreadable_screen_is_forwarded(self):
        self.gate.screen = lambda: None
        self.assertEqual(self._start(), [("send", b"\x13")])

    def test_without_stash_dir_ctrl_s_is_forwarded(self):
        gate = attach.DevinGate(screen=lambda: self.TEXT_SCREEN)
        self.assertEqual(gate.on_input(b"\x13", 1.0), [("send", b"\x13")])
        self.assertEqual(os.listdir(self.dir), [])

    def test_output_held_while_stashing(self):
        self._start()
        self.assertEqual(self.gate.on_output(CLEAR_SCREEN, 1.1), [])
        self.assertEqual(self.gate.stash_held, CLEAR_SCREEN)


class StashEditorScriptTest(unittest.TestCase):
    SCRIPT = str(SCRIPTS_DIR / "sb-agents-stash-editor.sh")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name
        self.draft = os.path.join(self.dir, "draft.txt")
        with open(self.draft, "w") as fh:
            fh.write("my draft\nsecond")

    def _run(self, **env):
        return subprocess.run(
            [self.SCRIPT, self.draft], env={**os.environ, **env},
            capture_output=True, text=True,
        )

    def test_request_copies_draft_and_empties_file(self):
        open(os.path.join(self.dir, "request"), "w").close()
        result = self._run(SB_AGENTS_STASH_DIR=self.dir)
        self.assertEqual(result.returncode, 0)
        with open(os.path.join(self.dir, "stash")) as fh:
            self.assertEqual(fh.read(), "my draft\nsecond")
        self.assertEqual(os.path.getsize(self.draft), 0)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "request")))

    def test_without_request_runs_real_editor_with_file_argument(self):
        fake = os.path.join(self.dir, "fake-editor.sh")
        with open(fake, "w") as fh:
            fh.write('#!/bin/sh\nprintf "%s" "$1" > "$2.seen"\n')
        os.chmod(fake, 0o755)
        result = self._run(SB_AGENTS_STASH_DIR=self.dir,
                           SB_AGENTS_REAL_EDITOR=f"{fake} --flag")
        self.assertEqual(result.returncode, 0)
        with open(self.draft + ".seen") as fh:
            self.assertEqual(fh.read(), "--flag")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "stash")))


class DevinGatePasteTest(unittest.TestCase):
    T = "l1\nl2\nl3"
    CHIP = "[Pasted text #1 +2 lines]"
    ROW = "\u276d " + CHIP
    RAW = b"\x1b[200~l1\nl2\nl3\x1b[201~"

    def setUp(self):
        self.screen_text = self.ROW
        self.cursor = (len(self.ROW), 0)
        self.clip = None
        self.gate = attach.DevinGate(
            screen=lambda: self.screen_text,
            cursor=lambda: self.cursor,
            clipboard=lambda: self.clip,
        )
        self.expansion = [("send", b"\x7f" * len(self.CHIP))]

    def test_split_paste_is_assembled(self):
        self.assertEqual(self.gate.on_input(b"\x1b[200~l1\nl2", 1.0), [])
        self.assertEqual(self.gate.on_input(b"\nl3\x1b[201~", 1.1),
                         [("send", self.RAW)])
        self.assertEqual(self.gate.last_paste, self.T)

    def test_bytes_around_paste_are_sent_in_order(self):
        self.assertEqual(
            self.gate.on_input(b"x" + self.RAW + b"y", 1.0),
            [("send", b"x"), ("send", self.RAW), ("send", b"y")],
        )

    def test_repeat_paste_with_chip_at_cursor_expands(self):
        self.gate.last_paste = self.T
        self.assertEqual(self.gate.on_input(self.RAW, 1.0), self.expansion)
        self.assertIsNone(self.gate.last_paste)

    def test_repeat_paste_cursor_not_after_chip_is_forwarded(self):
        self.gate.last_paste = self.T
        self.screen_text = self.ROW + "ab"
        self.cursor = (len(self.ROW) + 2, 0)
        self.assertEqual(self.gate.on_input(self.RAW, 1.0), [("send", self.RAW)])

    def test_different_paste_replaces_last_paste(self):
        self.gate.last_paste = "other"
        self.assertEqual(self.gate.on_input(self.RAW, 1.0), [("send", self.RAW)])
        self.assertEqual(self.gate.last_paste, self.T)

    def test_wrapped_chip_expands(self):
        self.gate.last_paste = self.T
        self.screen_text = "\u276d some words [Pasted text #1\n  +2 lines]"
        self.cursor = (11, 1)
        self.assertEqual(self.gate.on_input(self.RAW, 1.0), self.expansion)

    def test_cursor_row_beyond_screen_is_forwarded(self):
        self.gate.last_paste = self.T
        self.cursor = (5, 7)
        self.assertEqual(self.gate.on_input(self.RAW, 1.0), [("send", self.RAW)])

    def test_ctrl_v_tracks_then_expands(self):
        self.clip = self.T
        self.assertEqual(self.gate.on_input(b"\x16", 1.0), [("send", b"\x16")])
        self.assertEqual(self.gate.last_paste, self.T)
        self.assertEqual(self.gate.on_input(b"\x16", 1.1), self.expansion)

    def test_ctrl_v_without_clipboard_is_forwarded(self):
        self.gate.last_paste = "keep"
        self.assertEqual(self.gate.on_input(b"\x16", 1.0), [("send", b"\x16")])
        self.assertEqual(self.gate.last_paste, "keep")

    def test_left_and_ctrl_s_inside_paste_are_content(self):
        self.screen_text = screen(IDLE_LINE)
        self.cursor = (0, 0)
        body = b"\x1b[200~a\x1b[D\x13b\x1b[201~"
        self.assertEqual(self.gate.on_input(body, 1.0), [("send", body)])
        self.assertFalse(self.gate.quit)
        self.assertFalse(self.gate.stashing)

    def test_unterminated_paste_is_released_on_tick(self):
        self.assertEqual(self.gate.on_input(b"\x1b[200~abc", 1.0), [])
        self.assertEqual(self.gate.on_tick(3.1), [("send", b"\x1b[200~abc")])
        self.assertIsNone(self.gate.paste_buf)

    def test_without_screen_or_cursor_repeat_is_forwarded(self):
        gate = attach.DevinGate()
        gate.on_input(self.RAW, 1.0)
        self.assertEqual(gate.last_paste, self.T)
        self.assertEqual(gate.on_input(self.RAW, 1.1), [("send", self.RAW)])

    def _expand(self):
        self.gate.last_paste = "a\n\nb"
        self.screen_text = self.ROW
        self.assertEqual(self.gate.on_input(b"\x1b[200~a\n\nb\x1b[201~", 1.0),
                         self.expansion)

    def test_expansion_types_chunks_paced(self):
        self._expand()
        chunks = attach.paste_chunks("a\n\nb")
        self.assertEqual(self.gate.on_tick(1.02), [])
        self.assertEqual(self.gate.on_tick(1.04), [("send", chunks[0])])
        self.assertEqual(self.gate.on_tick(1.06), [])
        self.assertEqual(self.gate.on_tick(1.08), [("send", chunks[1])])
        self.assertEqual(self.gate.on_tick(1.12), [("send", chunks[2])])
        self.assertEqual(self.gate.on_tick(1.2), [])

    def _typing_one_chunk(self):
        self.gate.typing.extend(attach.paste_chunks("a\nb"))
        self.gate.type_last = 1.0

    def test_pending_input_follows_the_last_chunk_after_a_gap(self):
        self._typing_one_chunk()
        self.assertEqual(self.gate.on_input(b"zz", 1.01), [])
        self.assertEqual(self.gate.on_tick(1.05), [("send", _paste(b"a\nb"))])
        self.assertEqual(self.gate.on_tick(1.06), [])
        self.assertEqual(self.gate.on_tick(1.09), [("send", b"zz")])
        self.assertEqual(self.gate.type_pending, b"")
        self.assertEqual(self.gate.on_tick(1.2), [])

    def test_queued_left_is_judged_after_typing(self):
        self.screen_text = screen(IDLE_LINE)
        self._typing_one_chunk()
        self.assertEqual(self.gate.on_input(b"\x1b[D", 1.01), [])
        self.assertFalse(self.gate.quit)
        self.assertEqual(self.gate.on_tick(1.05), [("send", _paste(b"a\nb"))])
        self.assertEqual(self.gate.on_tick(1.09), [("quit",)])

    def test_input_queues_while_only_pending_remains(self):
        self.gate.type_pending = b"x"
        self.gate.type_last = 1.0
        self.assertEqual(self.gate.on_input(b"y", 1.01), [])
        self.assertEqual(self.gate.type_pending, b"xy")

    def test_cr_paste_body_is_normalised(self):
        self.gate.on_input(b"\x1b[200~a\r\nb\rc\x1b[201~", 1.0)
        self.assertEqual(self.gate.last_paste, "a\nb\nc")

    def test_cr_paste_then_ctrl_v_expands_with_lf_chunks(self):
        self.gate.on_input(b"\x1b[200~l1\rl2\rl3\x1b[201~", 1.0)
        self.clip = self.T
        self.assertEqual(self.gate.on_input(b"\x16", 1.1), self.expansion)
        self.assertTrue(self.gate.typing)
        for chunk in self.gate.typing:
            self.assertNotIn(b"\r", chunk)
        self.assertEqual(list(self.gate.typing), attach.paste_chunks(self.T))

    def test_chip_before_cursor_chars_variant_and_no_match(self):
        row = "\u276d [Pasted text #3 (123 chars)]"
        self.assertEqual(attach.chip_before_cursor(row, (len(row), 0)),
                         "[Pasted text #3 (123 chars)]")
        self.assertIsNone(attach.chip_before_cursor("\u276d hello", (7, 0)))


class DevinGateKeysTest(unittest.TestCase):
    def _gate(self, *lines):
        return attach.DevinGate(
            screen=lambda: screen(*(lines or ("\u276d typed text",))))

    def test_backslash_enter_in_one_read_becomes_newline(self):
        self.assertEqual(self._gate().on_input(b"abc\\\r", 1.0),
                         [("send", b"abc\n")])

    def test_backslash_then_enter_in_next_read(self):
        gate = self._gate()
        gate.on_input(b"\\", 1.0)
        self.assertEqual(gate.on_input(b"\r", 1.1), [("send", b"\x7f\n")])
        self.assertEqual(gate.last_key, b"")

    def test_plain_enter_and_non_adjacent_backslash_untouched(self):
        gate = self._gate()
        self.assertEqual(gate.on_input(b"abc\r", 1.0), [("send", b"abc\r")])
        self.assertEqual(gate.on_input(b"\\x\r", 1.1), [("send", b"\\x\r")])

    def test_paste_ending_in_backslash_does_not_arm_the_rewrite(self):
        gate = self._gate()
        gate.on_input(b"\\", 1.0)
        gate.on_input(b"\x1b[200~ab\\\x1b[201~", 1.1)
        self.assertEqual(gate.on_input(b"\r", 1.2), [("send", b"\r")])

    def test_question_mark_on_empty_prompt_opens_shortcuts(self):
        for line in (IDLE_LINE, BUSY_LINE):
            gate = self._gate(line)
            self.assertEqual(gate.on_input(b"?", 1.0), [("send", b"/shortcuts")])
            self.assertEqual(list(gate.typing), [b"\r"])
            self.assertEqual(gate.on_tick(1.02), [])
            self.assertEqual(gate.on_tick(1.04), [("send", b"\r")])

    def test_question_mark_elsewhere_is_forwarded(self):
        self.assertEqual(self._gate().on_input(b"?", 1.0), [("send", b"?")])
        self.assertEqual(self._gate(IDLE_LINE).on_input(b"a?", 1.0),
                         [("send", b"a?")])
        self.assertEqual(attach.DevinGate().on_input(b"?", 1.0),
                         [("send", b"?")])

    def test_rewritten_enter_then_left_still_reaches_left_logic(self):
        gate = self._gate()
        gate.on_input(b"\\", 1.0)
        self.assertEqual(gate.on_input(b"\r" + LEFT, 1.1),
                         [("send", b"\x7f\n" + LEFT)])


class ClipboardTextTest(unittest.TestCase):
    def _run(self, cmd):
        old = os.environ.get("SB_AGENTS_CLIPBOARD_CMD")
        os.environ["SB_AGENTS_CLIPBOARD_CMD"] = cmd
        try:
            return attach.clipboard_text()
        finally:
            if old is None:
                del os.environ["SB_AGENTS_CLIPBOARD_CMD"]
            else:
                os.environ["SB_AGENTS_CLIPBOARD_CMD"] = old

    def test_reads_command_output(self):
        self.assertEqual(self._run("printf 'a\\nb'"), "a\nb")

    def test_failing_or_missing_command_is_none(self):
        self.assertIsNone(self._run("false"))
        self.assertIsNone(self._run("/nonexistent-sb-clip"))
        self.assertIsNone(self._run("printf ''"))


class TerminateTest(unittest.TestCase):
    """_terminate must end the child promptly and always reap it."""

    def test_child_honouring_sigterm_exits_within_grace(self):
        pid, fd = _spawn("import time; time.sleep(30)")
        try:
            t0 = time.time()
            status = attach._terminate(pid, fd, term_wait_s=1.5)
            elapsed = time.time() - t0
            self.assertIsNotNone(status)
            self.assertEqual(os.WTERMSIG(status), signal.SIGTERM)
            self.assertLess(elapsed, 1.0)
            self.assertTrue(_reaped(pid))
        finally:
            os.close(fd)

    def test_child_ignoring_sigterm_is_killed_after_grace(self):
        pid, fd = _spawn(
            "import signal, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "print('ready', flush=True)\n"
            "time.sleep(30)"
        )
        try:
            os.read(fd, 16)  # handler installed
            t0 = time.time()
            status = attach._terminate(pid, fd, term_wait_s=0.2, kill_wait_s=2.0)
            elapsed = time.time() - t0
            self.assertIsNotNone(status)
            self.assertEqual(os.WTERMSIG(status), signal.SIGKILL)
            self.assertGreaterEqual(elapsed, 0.2)
            self.assertLess(elapsed, 1.5)
            self.assertTrue(_reaped(pid))
        finally:
            os.close(fd)

    def test_child_closing_its_pty_before_exit_is_not_killed(self):
        # claude closes the terminal, then finishes shutting down. An EOF
        # on the PTY must not be taken as "stuck" and escalated to SIGKILL.
        pid, fd = _spawn(
            "import os, signal, sys, time\n"
            "def bye(*_):\n"
            "    os.close(1)\n"
            "    time.sleep(0.3)\n"
            "    os._exit(0)\n"
            "signal.signal(signal.SIGTERM, bye)\n"
            "print('ready', flush=True)\n"
            "time.sleep(30)"
        )
        try:
            os.read(fd, 16)  # handler installed
            status = attach._terminate(pid, fd, term_wait_s=1.5)
            self.assertIsNotNone(status)
            self.assertTrue(os.WIFEXITED(status), f"status={status}")
            self.assertEqual(os.WEXITSTATUS(status), 0)
            self.assertTrue(_reaped(pid))
        finally:
            os.close(fd)

    def test_bounce_grace_is_well_under_old_drain_timeout(self):
        # The old path waited 3 s for claude to quit on Esc before
        # signalling; claude 2.1.259 never does, so the grace must be short.
        self.assertLessEqual(attach.BOUNCE_TERM_GRACE_S, 1.5)



class StartupCaptureTest(unittest.TestCase):
    """StartupCapture records the first seconds of a session to disk."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _files(self):
        return sorted(os.listdir(self.tmp))

    def test_records_output_input_and_meta_within_window(self):
        import json
        cap = attach.StartupCapture(self.tmp, "attach-abc", window_s=5.0,
                                    record_input=True)
        cap.start(100.0, argv=["claude", "attach", "abc"], rows=40, cols=140)
        cap.on_output(b"\x1b[?1049h\x1b[2J", 100.2)
        cap.on_output(b"frame", 100.3)
        cap.on_input(b"\r", 100.4)
        cap.on_tick(103.0)
        self.assertFalse(cap.done, "window still open: nothing written yet")
        self.assertEqual(self._files(), [])
        cap.on_tick(105.0)
        self.assertTrue(cap.done)
        names = self._files()
        self.assertEqual(len(names), 3)
        self.assertTrue(all(n.startswith("attach-abc-") for n in names))
        out, inp, meta = cap.paths
        self.assertEqual(open(out, "rb").read(), b"\x1b[?1049h\x1b[2Jframe")
        self.assertEqual(open(inp, "rb").read(), b"\r")
        m = json.load(open(meta))
        self.assertEqual(m["rows"], 40)
        self.assertEqual(m["cols"], 140)
        self.assertEqual(m["argv"], ["claude", "attach", "abc"])
        self.assertAlmostEqual(m["first_output_s"], 0.2)
        self.assertAlmostEqual(m["alt_screen_s"], 0.2)
        self.assertEqual(m["bytes_out"], 17)
        self.assertEqual(m["bytes_in"], 1)
        self.assertEqual(m["flush_reason"], "window")

    def test_default_capture_keeps_keystrokes_out_of_disk(self):
        import json
        cap = attach.StartupCapture(self.tmp, "x", window_s=5.0)
        cap.start(10.0)
        cap.on_input(b"hunter2", 10.5)
        cap.on_input(b"\r", 11.0)
        cap.flush("exit")
        self.assertEqual(len(self._files()), 2)
        self.assertFalse(any(n.endswith(".in") for n in self._files()))
        self.assertIsNone(cap.paths[1])
        raw = open(cap.paths[2]).read()
        self.assertNotIn("hunter2", raw)
        m = json.loads(raw)
        self.assertEqual(m["input_events"], [[0.5, 7], [1.0, 1]])
        self.assertEqual(m["bytes_in"], 8)

    def test_input_events_are_capped(self):
        cap = attach.StartupCapture(self.tmp, "x", window_s=100.0)
        cap.start(0.0)
        for i in range(attach.CAPTURE_MAX_INPUT_EVENTS + 50):
            cap.on_input(b"k", 1.0)
        self.assertEqual(len(cap.meta["input_events"]),
                         attach.CAPTURE_MAX_INPUT_EVENTS)
        self.assertEqual(cap.meta["bytes_in"], attach.CAPTURE_MAX_INPUT_EVENTS + 50)

    def test_capture_files_are_owner_only(self):
        import stat
        base = os.path.join(self.tmp, "new")
        cap = attach.StartupCapture(base, "x", record_input=True)
        cap.start(0.0)
        cap.flush("exit")
        self.assertEqual(stat.S_IMODE(os.stat(base).st_mode), 0o700)
        for path in cap.paths:
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_output_after_window_is_not_recorded(self):
        cap = attach.StartupCapture(self.tmp, "attach-abc", window_s=1.0)
        cap.start(0.0)
        cap.on_output(b"early", 0.5)
        cap.on_output(b"late", 1.5)
        self.assertTrue(cap.done)
        self.assertEqual(open(cap.paths[0], "rb").read(), b"early")

    def test_caps_bytes_but_counts_them(self):
        import json
        cap = attach.StartupCapture(self.tmp, "x", window_s=1.0, max_out=4,
                                    max_in=2, record_input=True)
        cap.start(0.0)
        cap.on_output(b"abcdef", 0.1)
        cap.on_input(b"xyz", 0.2)
        cap.flush("exit")
        self.assertEqual(open(cap.paths[0], "rb").read(), b"abcd")
        self.assertEqual(open(cap.paths[1], "rb").read(), b"xy")
        m = json.load(open(cap.paths[2]))
        self.assertEqual((m["bytes_out"], m["bytes_in"]), (6, 3))
        self.assertEqual(m["flush_reason"], "exit")

    def test_flush_is_idempotent_and_before_start_is_harmless(self):
        cap = attach.StartupCapture(self.tmp, "x")
        cap.on_output(b"ignored", 1.0)  # not started: nothing recorded
        cap.flush("exit")
        cap.flush("window")
        self.assertEqual(len(self._files()), 2)
        self.assertEqual(open(cap.paths[0], "rb").read(), b"")

    def test_rotation_keeps_newest_sessions(self):
        for i in range(4):
            cap = attach.StartupCapture(self.tmp, f"s{i}", keep=2)
            cap.start(0.0)
            cap.flush("exit")
            os.utime(cap.paths[2], (i + 1, i + 1))
        names = self._files()
        self.assertEqual(len(names), 4)
        self.assertTrue(all(n.startswith(("s2-", "s3-")) for n in names),
                        names)

    def test_unwritable_directory_is_swallowed(self):
        cap = attach.StartupCapture(os.path.join(self.tmp, "f", "x"), "x")
        open(os.path.join(self.tmp, "f"), "w").close()  # a file, not a dir
        cap.start(0.0)
        cap.flush("exit")  # must not raise
        self.assertTrue(cap.done)
        self.assertEqual(cap.paths, ())


class CaptureEnvTest(unittest.TestCase):
    def test_capture_dir_default_is_workspace_tmp(self):
        d = attach.capture_dir_from_env({})
        self.assertTrue(d.endswith(os.path.join("tmp", "attach-debug")), d)
        self.assertNotIn("scripts", os.path.relpath(d, os.path.dirname(d)))

    def test_capture_dir_override_and_off_switch(self):
        self.assertEqual(
            attach.capture_dir_from_env({"SB_AGENTS_ATTACH_CAPTURE_DIR": "/x"}),
            "/x")
        self.assertEqual(
            attach.capture_dir_from_env({"SB_AGENTS_ATTACH_CAPTURE": "0",
                                         "SB_AGENTS_ATTACH_CAPTURE_DIR": "/x"}),
            "")

    def test_capture_input_is_opt_in(self):
        self.assertFalse(attach.capture_input_from_env({}))
        self.assertFalse(
            attach.capture_input_from_env({"SB_AGENTS_ATTACH_CAPTURE_INPUT": "0"}))
        self.assertTrue(
            attach.capture_input_from_env({"SB_AGENTS_ATTACH_CAPTURE_INPUT": "1"}))

    def test_full_repaint_on_by_default(self):
        self.assertEqual(attach.claude_child_env({}),
                         {"CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT": "1"})

    def test_full_repaint_opt_out_and_user_value_wins(self):
        self.assertEqual(
            attach.claude_child_env({"SB_AGENTS_ATTACH_FULL_REPAINT": "0"}), {})
        self.assertEqual(
            attach.claude_child_env({"CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT": "0"}),
            {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
