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


def response(*agents):
    return subprocess.CompletedProcess([], 0, json.dumps({"agents": [
        {"agent": name, "windows": {"5h": {"used_percent": used}}}
        for name, used in agents
    ], "errors": {"ignored": "error"}}))


class AgentUsageTests(unittest.TestCase):
    def setUp(self):
        plugin._line = None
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
                self.assertEqual(plugin.pre_llm_call(), "[agent usage 5h] claude 8% · codex 49%")
                command.assert_called_once_with([plugin._CLI, "usage", "--window", "5h", "--json"], capture_output=True, text=True, check=True, timeout=30)
            finally:
                release.set()
                finished.wait(2)

    def test_stale_cache_starts_one_refresh_and_returns_old_line(self):
        plugin._line = "old"
        plugin._updated_at = 0
        with patch.object(plugin.time, "monotonic", return_value=301), patch.object(plugin.threading, "Thread") as thread:
            self.assertEqual(plugin.pre_llm_call(), "old")
            self.assertEqual(plugin.pre_llm_call(), "old")
            thread.assert_called_once_with(target=plugin._refresh, daemon=True)
            thread.return_value.start.assert_called_once()

    def test_error_clears_cache(self):
        plugin._line = "old"
        plugin._refreshing = True
        with patch.object(plugin.subprocess, "run", side_effect=OSError("failed")):
            plugin._refresh()
        self.assertIsNone(plugin.pre_llm_call())
        self.assertFalse(plugin._refreshing)

    def test_excluded_sessions_do_not_refresh(self):
        plugin._line = "cached"
        with patch.object(plugin.threading, "Thread") as thread:
            for kwargs in ({"platform": "cron"}, {"platform": "subagent"}, {"parent_session_id": "parent"}):
                self.assertIsNone(plugin.pre_llm_call(**kwargs))
            thread.assert_not_called()

    def test_threshold_and_missing_values(self):
        data = json.loads(response(("low", 79.9), ("at", 80), ("high", 85), ("missing", None)).stdout)
        self.assertEqual(plugin._format_usage(data), "[agent usage 5h] low 80% · at 80%⚠ · high 85%⚠")
        self.assertIsNone(plugin._format_usage({"agents": []}))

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
            self.assertEqual(plugin.pre_llm_call(), "[agent usage 5h] claude 8%")
            command.assert_called_once()
        ctx.register_hook.assert_called_once_with("pre_llm_call", plugin.pre_llm_call)


if __name__ == "__main__":
    unittest.main()
