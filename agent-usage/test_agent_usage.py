from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location("agent_usage", Path(__file__).with_name("__init__.py"))
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def response(*agents):
    windows = []
    for agent in agents:
        name, used, *rest = agent
        window = {"used_percent": used}
        if rest:
            window["resets_at"] = rest[0]
        windows.append({"agent": name, "windows": {"5h": window}})
    return subprocess.CompletedProcess([], 0, json.dumps({"agents": windows, "errors": {"ignored": "error"}}))


def response_windows(*agents):
    return subprocess.CompletedProcess([], 0, json.dumps({"agents": [{"agent": n, "windows": w} for n, w in agents]}))


class AgentUsageTests(unittest.TestCase):
    def setUp(self):
        plugin._entries = None
        plugin._updated_at = None
        plugin._refreshing = False

    def test_first_call_and_cache_are_nonblocking(self):
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def run(*args, **kwargs):
            started.set()
            release.wait(2)
            return response(("claude", 8), ("codex", 49))

        real_refresh = plugin._refresh
        def refresh():
            try:
                real_refresh()
            finally:
                finished.set()

        with patch.object(plugin.subprocess, "run", side_effect=run) as command, patch.object(plugin, "_refresh", refresh):
            try:
                self.assertIsNone(plugin.pre_llm_call())
                self.assertTrue(started.wait(2))
                self.assertIsNone(plugin.pre_llm_call())
                self.assertEqual(command.call_count, 1)
                release.set()
                self.assertTrue(finished.wait(2))
                self.assertEqual(plugin.pre_llm_call(), "[agent usage] claude 5h 8% · codex 5h 49%")
                command.assert_called_once_with([plugin._CLI, "usage", "--window", "all", "--json"], capture_output=True, text=True, check=True, timeout=30)
            finally:
                release.set()
                finished.wait(2)

    def test_stale_cache_starts_one_refresh_and_returns_old_line(self):
        plugin._entries = [("old", [("5h", 10, None)])]
        plugin._updated_at = 0
        with patch.object(plugin.time, "monotonic", return_value=301), patch.object(plugin.threading, "Thread") as thread:
            self.assertEqual(plugin.pre_llm_call(), "[agent usage] old 5h 10%")
            self.assertEqual(plugin.pre_llm_call(), "[agent usage] old 5h 10%")
            thread.assert_called_once_with(target=plugin._refresh, daemon=True)
            thread.return_value.start.assert_called_once()

    def test_time_left_is_computed_at_injection_time(self):
        plugin._entries = [("codex", [("5h", 69, datetime(2026, 1, 1, 14, 10, tzinfo=timezone.utc))])]
        plugin._updated_at = 0
        with patch.object(plugin.time, "monotonic", return_value=301), patch.object(plugin.threading, "Thread"), patch.object(plugin, "_now", return_value=NOW):
            plugin.pre_llm_call()
        with patch.object(plugin.time, "monotonic", return_value=301), patch.object(plugin.threading, "Thread"), patch.object(plugin, "_now", return_value=NOW.replace(hour=13, minute=50)):
            self.assertEqual(plugin.pre_llm_call(), "[agent usage] codex 5h 69% (reset 20m)")

    def test_error_clears_cache(self):
        plugin._entries = [("old", [("5h", 10, None)])]
        plugin._refreshing = True
        with patch.object(plugin.subprocess, "run", side_effect=OSError("failed")):
            plugin._refresh()
        self.assertIsNone(plugin.pre_llm_call())
        self.assertFalse(plugin._refreshing)

    def test_excluded_sessions_do_not_refresh(self):
        plugin._entries = [("cached", [("5h", 10, None)])]
        with patch.object(plugin.threading, "Thread") as thread:
            for kwargs in ({"platform": "cron"}, {"platform": "subagent"}, {"parent_session_id": "parent"}):
                self.assertIsNone(plugin.pre_llm_call(**kwargs))
            thread.assert_not_called()

    def test_threshold_and_missing_values(self):
        data = json.loads(response(("low", 79.9), ("at", 80), ("high", 85), ("missing", None)).stdout)
        entries = plugin._parse_usage(data)
        self.assertEqual(plugin._format_usage(entries, NOW), "[agent usage] low 5h 80% · at 5h 80%⚠ · high 5h 85%⚠")
        self.assertIsNone(plugin._format_usage(plugin._parse_usage({"agents": []}), NOW))

    def test_reset_formatting_and_timezones(self):
        data = json.loads(response(
            ("codex", 69, "2026-01-01T14:10:00Z"),
            ("under", 20, "2026-01-01T12:25:00+00:00"),
            ("whole", 40, "2026-01-01T14:00:00Z"),
            ("past", 50, "2026-01-01T11:59:00Z"),
            ("null", 60, None),
            ("bad", 70, "not-a-date"),
            ("high", 85, "2026-01-01T14:10:00Z"),
        ).stdout)
        entries = plugin._parse_usage(data)
        self.assertEqual(
            plugin._format_usage(entries, NOW),
            "[agent usage] codex 5h 69% (reset 2h10m) · under 5h 20% (reset 25m) · whole 5h 40% (reset 2h) · past 5h 50% · null 5h 60% · bad 5h 70% · high 5h 85%⚠ (reset 2h10m)",
        )

    def test_weekly_window_shown_and_reset_only_when_blocking(self):
        data = json.loads(response_windows(
            ("claude", {"5h": {"used_percent": 14, "resets_at": "2026-01-01T13:30:00Z"}, "week": {"used_percent": 13, "resets_at": "2026-01-06T09:00:00Z"}}),
            ("agy-gemini", {"week": {"used_percent": 100, "resets_at": "2026-01-03T08:38:00Z"}}),
        ).stdout)
        self.assertEqual(
            plugin._format_usage(plugin._parse_usage(data), NOW),
            "[agent usage] claude 5h 14% (reset 1h30m) w 13% · agy-gemini w 100%⚠ (reset 1d20h)",
        )

    def test_register(self):
        ctx = Mock()
        finished = threading.Event()
        real_refresh = plugin._refresh

        def refresh():
            try:
                real_refresh()
            finally:
                finished.set()

        with patch.object(plugin.subprocess, "run", return_value=response(("claude", 8))) as command, patch.object(plugin, "_refresh", refresh):
            plugin.register(ctx)
            self.assertTrue(finished.wait(2))
            self.assertEqual(plugin.pre_llm_call(), "[agent usage] claude 5h 8%")
            command.assert_called_once()
        ctx.register_hook.assert_called_once_with("pre_llm_call", plugin.pre_llm_call)


if __name__ == "__main__":
    unittest.main()
