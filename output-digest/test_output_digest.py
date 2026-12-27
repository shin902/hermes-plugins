"""Tests for the output-digest plugin (unittest, stdlib only)."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent


def _load_plugin():
    name = "output_digest_plugin_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


PKG = _load_plugin()
DIGEST = PKG.digest


class FakeCtx:
    def __init__(self, config=None):
        self.config = dict(config or {})
        self.hooks = {}

    def get_config(self, key, default=None):
        return self.config.get(key, default)

    def register_hook(self, name, callback, **kwargs):
        self.hooks[name] = callback


class DigestTestCase(unittest.TestCase):
    def setUp(self):
        self._old_home = os.environ.get("HERMES_HOME")
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        os.environ["HERMES_HOME"] = str(self.home)
        PKG._CTX = None
        with PKG._LOCK:
            PKG._CRON_SESSIONS.clear()
            PKG._KNOWN_PATHS.clear()

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = self._old_home
        self._tmp.cleanup()

    def transform(self, result, tool="terminal", tool_call_id="call-1", session_id="s1", **kw):
        return PKG.transform_tool_result(
            tool_name=tool, args={}, result=result, tool_call_id=tool_call_id,
            session_id=session_id, status="ok", **kw,
        )

    @property
    def spill_dir(self):
        return self.home / "cache" / "spillover"

    @property
    def usage_file(self):
        return self.home / "plugin-data" / "output-digest" / "usage.jsonl"

    def usage_rows(self):
        if not self.usage_file.exists():
            return []
        return [json.loads(line) for line in self.usage_file.read_text(encoding="utf-8").splitlines()]

    @staticmethod
    def path_from(text):
        match = re.search(r"path: (\S+)", text)
        if not match:
            match = re.search(r'read_file\("([^"]+)"', text)
        assert match, text[:200]
        return match.group(1)


class NoneConditionsTests(DigestTestCase):
    def test_non_string_and_threshold_exact_and_plus_one(self):
        self.assertIsNone(self.transform({"output": "x" * 20000}))
        self.assertIsNone(self.transform("a" * 16384))
        out = self.transform("a" * 16385)
        self.assertIsInstance(out, str)
        self.assertLess(len(out.encode()), 16385)

    def test_tool_call_id_empty_or_batch(self):
        long_text = "a" * 20000
        self.assertIsNone(self.transform(long_text, tool_call_id=""))
        self.assertIsNone(self.transform(long_text, tool_call_id="   "))
        self.assertIsNone(self.transform(long_text, tool_call_id="batch#1"))
        self.assertIsNotNone(self.transform(long_text, tool_call_id="call-ok"))

    def test_excluded_tools_and_prefix(self):
        long_text = "a" * 20000
        for tool in sorted(DIGEST.DEFAULT_EXCLUDED):
            with self.subTest(tool=tool):
                self.assertIsNone(self.transform(long_text, tool=tool))
        self.assertIsNone(self.transform(long_text, tool="mcp__hermes__read_file"))
        self.assertIsNotNone(self.transform(long_text, tool="mcp__hermes__terminal"))

    def test_double_processing_markers(self):
        self.assertIsNone(self.transform("a" * 20000 + "<persisted-output>"))
        self.assertIsNone(self.transform("a" * 20000 + "[output-digest]"))
        first = self.transform("a" * 20000)
        self.assertIsNotNone(first)
        self.assertIsNone(self.transform(first))

    def test_cron_platform_marks_session(self):
        PKG.note_platform(session_id="cron-1", platform="cron", model="m")
        self.assertIsNone(self.transform("a" * 20000, session_id="cron-1"))
        PKG.note_platform(session_id="cron-2", platform="cron", turn_id="t")
        self.assertIsNone(self.transform("a" * 20000, session_id="cron-2"))
        self.assertIsNotNone(self.transform("a" * 20000, session_id="normal-1"))

    def test_save_failure_returns_none(self):
        (self.home / "cache").mkdir(parents=True)
        (self.home / "cache" / "spillover").write_text("not a directory", encoding="utf-8")
        self.assertIsNone(self.transform("a" * 20000))

    def test_no_gain_above_seventy_percent(self):
        ctx = FakeCtx({"threshold_bytes": 1000})
        PKG.register(ctx)
        # A 1001-byte result cannot shrink under 70% because head+tail alone are 2000+ bytes.
        self.assertIsNone(self.transform("a" * 1001))

    def test_config_values_and_invalid_fallbacks(self):
        ctx = FakeCtx({"threshold_bytes": 12000, "exclude_tools": ["custom_tool"]})
        PKG.register(ctx)
        self.assertIsNone(self.transform("a" * 12000, tool="terminal"))
        self.assertIsNone(self.transform("a" * 13000, tool="custom_tool"))
        self.assertIsNone(self.transform("a" * 13000, tool="mcp__hermes__custom_tool"))
        self.assertIsNotNone(self.transform("a" * 13001, tool="terminal"))

        bad = FakeCtx({"threshold_bytes": "huge", "exclude_tools": "nope"})
        PKG.register(bad)
        self.assertIsNone(self.transform("a" * 16384))
        self.assertIsNotNone(self.transform("a" * 16385))

    def test_zero_failure_lines_are_not_errors(self):
        lines = ["0 failed", "0 errors", "no errors", "tests: 0 failed", "done"]
        text = "\n".join(lines * 1200)
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertNotIn("L1: 0 failed", out)
        self.assertNotIn("L2: 0 errors", out)
        self.assertNotIn("L3: no errors", out)
        self.assertIn("L4: tests: 0 failed", out)

    def test_empty_json_field_error_candidates_and_boundaries(self):
        boundary = [
            ('  "last_error": null,', False),
            ('"error_count": 0,', False),
            ('"error_flag": false,', False),
            ('"last_error": "",', False),
            ('"last\\u005ferror" :  null  ,  ', False),
            ('"last_error": "0",', True),
            ('"last_error": "boom",', True),
            ('"error_flag": true,', True),
            ('"error_count": 5,', True),
            ('"last_error": null, "other": 1,', True),
            ('"last_error": "boom", "last_error": null,', True),
            ('"last_error": null' + " " * 5000 + "trailing", True),
        ]
        filler = [f"info {i:04d} " + "x" * 40 for i in range(400)]
        lines = filler[:200] + [line for line, _ in boundary] + filler[200:]
        out = self.transform("\n".join(lines))
        self.assertIsNotNone(out)
        for offset, (line, kept) in enumerate(boundary):
            lineno = 200 + offset + 1
            with self.subTest(line=line):
                if kept:
                    self.assertIn(f"L{lineno}: ", out)
                else:
                    self.assertNotIn(f"L{lineno}: ", out)

    def test_deeply_nested_error_candidate_does_not_recurse(self):
        deep = '"error": ' + "[" * 5000 + "]" * 5000
        filler = [f"info {i:04d} " + "x" * 40 for i in range(400)]
        lines = filler[:200] + [deep] + filler[200:]
        out = self.transform("\n".join(lines))
        self.assertIsNotNone(out)
        self.assertIn('L201: "error": [', out)


class DigestFormatTests(DigestTestCase):
    def test_terminal_800_line_json(self):
        lines = [f"line {i:03d} " + "a" * 30 for i in range(1, 801)]
        lines[399] = "ERROR something broke at line 400"
        original = {"output": "\n".join(lines), "exit_code": 7, "error": None, "cwd": "/tmp"}
        result = json.dumps(original, ensure_ascii=False)
        self.assertGreater(len(result.encode()), 16384)

        out = self.transform(result)
        self.assertIsInstance(out, str)
        parsed = json.loads(out)
        self.assertEqual(list(parsed.keys()), list(original.keys()))
        self.assertEqual(parsed["exit_code"], 7)
        self.assertEqual(parsed["cwd"], "/tmp")
        self.assertIsNone(parsed["error"])
        output = parsed["output"]
        self.assertTrue(output.startswith("[output-digest]"))
        self.assertIn("terminal", output.split("\n")[0])
        self.assertIn("L400: ERROR something broke at line 400", output)

        path = self.path_from(output)
        saved = Path(path)
        self.assertTrue(saved.is_absolute())
        self.assertEqual(saved.parent, self.spill_dir)
        self.assertTrue(saved.name.startswith("digest-"))
        self.assertEqual(saved.read_bytes(), "\n".join(lines).encode("utf-8"))
        self.assertEqual(saved.read_text(encoding="utf-8").splitlines()[399], lines[399])
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.spill_dir.stat().st_mode), 0o700)
        self.assertIn("first 2000 bytes", output)
        self.assertIn("last 2000 bytes", output)
        self.assertIn("Do not rerun the same command", output)
        self.assertIn("read_file(", output)

    def test_error_line_number_caps(self):
        lines = [f"normal {i} " + "n" * 40 for i in range(1, 500)]
        for idx in range(1, 16):
            lines[idx * 20] = f"error at {idx}"
        text = "\n".join(lines)
        out = self.transform(text)
        self.assertIsNotNone(out)
        found = re.findall(r"^L(\d+): error at (\d+)$", out, re.M)
        self.assertEqual(len(found), 10)
        self.assertEqual([(int(n), int(i)) for n, i in found[:5]], [(21, 1), (41, 2), (61, 3), (81, 4), (101, 5)])
        self.assertEqual([int(i) for _, i in found[-5:]], [11, 12, 13, 14, 15])
        saved = Path(self.path_from(out)).read_text(encoding="utf-8").splitlines()
        for lineno, idx in found:
            self.assertEqual(saved[int(lineno) - 1], f"error at {idx}")

    def test_multibyte_japanese_and_emoji(self):
        text = ("日本語😀の長い行\n" * 2500)
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertNotIn("\ufffd", out)
        self.assertLess(len(out.encode()), len(text.encode()))
        saved = Path(self.path_from(out)).read_text(encoding="utf-8")
        self.assertEqual(saved, text)
        # Head and tail are cut at character boundaries and still decode.
        head_part = out.split("--- first 2000 bytes ---\n", 1)[1].split("\n--- last 2000 bytes ---", 1)[0]
        tail_part = out.split("--- last 2000 bytes ---\n", 1)[1].split("\nRead only", 1)[0]
        self.assertLessEqual(len(head_part.encode()), 2000)
        self.assertLessEqual(len(tail_part.encode()), 2000)

    def test_single_line_100kb(self):
        text = "😀" * 25001
        self.assertGreater(len(text.encode()), 100000)
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertNotIn("\ufffd", out)
        self.assertIn("1 lines", out.split("\n")[0])
        saved = Path(self.path_from(out)).read_text(encoding="utf-8")
        self.assertEqual(saved, text)

    def test_crlf_not_broken(self):
        lines = [f"row {i} error maybe" for i in range(1, 1200)]
        text = "\r\n".join(lines)
        self.assertGreater(len(text.encode()), 16384)
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertNotIn("\r", out)
        self.assertEqual(Path(self.path_from(out)).read_bytes(), text.encode("utf-8"))


class JsonShapeTests(DigestTestCase):
    def test_big_array_json_pretty_saved(self):
        obj = [{"i": i, "label": "item-" + "x" * 20} for i in range(800)]
        result = json.dumps(obj, ensure_ascii=False)
        self.assertGreater(len(result.encode()), 16384)
        out = self.transform(result)
        self.assertIsNotNone(out)
        self.assertTrue(out.startswith("[output-digest]"))
        saved = Path(self.path_from(out)).read_text(encoding="utf-8")
        self.assertEqual(saved, json.dumps(obj, ensure_ascii=False, indent=1))
        self.assertLess(len(out.encode()), len(result.encode()))

    def test_nested_long_string_replaced(self):
        obj = {"meta": {"note": "y" * 20000}, "count": 2, "ok": True}
        result = json.dumps(obj, ensure_ascii=False)
        out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        self.assertEqual(list(parsed.keys()), ["meta", "count", "ok"])
        self.assertEqual(parsed["count"], 2)
        self.assertIs(parsed["ok"], True)
        note = parsed["meta"]["note"]
        self.assertIn("[output-digest]", note)
        path = self.path_from(note)
        self.assertEqual(Path(path).read_text(encoding="utf-8"), "y" * 20000)

    def test_two_long_values_do_not_collide(self):
        obj = {"a": "A" * 9000, "b": "B" * 9000}
        result = json.dumps(obj, ensure_ascii=False)
        out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        path_a = self.path_from(parsed["a"])
        path_b = self.path_from(parsed["b"])
        self.assertNotEqual(path_a, path_b)
        self.assertTrue(path_a.endswith(".txt") and path_b.endswith(".txt"))
        self.assertEqual(Path(path_a).read_text(encoding="utf-8"), "A" * 9000)
        self.assertEqual(Path(path_b).read_text(encoding="utf-8"), "B" * 9000)

    def test_long_error_and_stderr_keep_head_and_tail(self):
        err = "ERRORSTART" + "E" * 9000 + "ERROREND"
        errout = "STDERRSTART" + "S" * 9000 + "STDERREND"
        result = json.dumps({"error": err, "stderr": errout, "exit_code": 1})
        out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        self.assertIn("ERRORSTART", parsed["error"])
        self.assertIn("ERROREND", parsed["error"])
        self.assertIn("STDERRSTART", parsed["stderr"])
        self.assertIn("STDERREND", parsed["stderr"])
        self.assertEqual(parsed["exit_code"], 1)

    def test_cronjob_manage_empty_error_fields_do_not_fill_error_section(self):
        jobs = []
        for i in range(200):
            jobs.append({
                "id": f"job-{i:04d}",
                "name": "nightly sync",
                "schedule": "0 3 * * *",
                "enabled": False,
                "error_enabled": False,
                "last_error": None,
                "errors": 0,
                "last_execution_error": "",
            })
        jobs[100]["last_error"] = "permission denied: connect timeout"
        result = json.dumps({"success": True, "jobs": jobs}, ensure_ascii=False, indent=1)
        self.assertGreater(len(result.encode()), 16384)
        out = self.transform(result, tool="cronjob_manage", tool_call_id="cron-err-1")
        self.assertIsNotNone(out)
        found = re.findall(r"^L(\d+): (.+)$", out, re.M)
        self.assertEqual(len(found), 1)
        lineno, body = found[0]
        self.assertIn("permission denied: connect timeout", body)
        saved_text = Path(self.path_from(out)).read_text(encoding="utf-8")
        saved_lines = saved_text.splitlines()
        index = int(lineno) - 1
        self.assertEqual(saved_lines[index], body)
        self.assertIn('"last_error": null,', saved_text)
        self.assertIn('"error_enabled": false,', saved_text)
        self.assertIn('"errors": 0,', saved_text)
        self.assertIn('"last_execution_error": ""', saved_text)
        prefix_bytes = len("\n".join(saved_lines[:index]).encode("utf-8"))
        suffix_bytes = len("\n".join(saved_lines[index + 1:]).encode("utf-8"))
        self.assertGreater(prefix_bytes, DIGEST.HEAD_BYTES)
        self.assertGreater(suffix_bytes, DIGEST.TAIL_BYTES)

    def test_full_output_path_used_without_new_save(self):
        full = self.home / "terminal-full.log"
        lines = [f"line {i} ok" for i in range(1, 101)]
        lines[6] = "FATAL boom at line 7"
        full.write_text("\n".join(lines), encoding="utf-8")
        obj = {
            "output": "truncated " + "x" * 17000,
            "exit_code": 2,
            "full_output_path": str(full),
            "truncation_note": "see file",
        }
        result = json.dumps(obj, ensure_ascii=False)
        out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        self.assertEqual(parsed["exit_code"], 2)
        output = parsed["output"]
        self.assertIn(str(full), output)
        self.assertNotIn("cache/spillover", output)
        self.assertIn("L7: FATAL boom at line 7", output)
        self.assertFalse(self.spill_dir.exists() and any(self.spill_dir.iterdir()))
        self.assertEqual(full.read_text(encoding="utf-8"), "\n".join(lines))


class RecordingTests(DigestTestCase):
    def test_digest_and_readback_records_without_content(self):
        body = "SECRET_BODY_TOKEN " + ("z" * 20000)
        out = self.transform(body, tool="terminal", tool_call_id="rec-1", session_id="sess-r")
        self.assertIsNotNone(out)
        path = self.path_from(out)
        rows = self.usage_rows()
        self.assertEqual(len(rows), 1)
        event = rows[0]
        self.assertEqual(set(event), {"ts", "event", "session_id", "tool_call_id", "tool", "bytes", "digest_bytes", "path"})
        self.assertEqual(event["event"], "digest")
        self.assertEqual(event["session_id"], "sess-r")
        self.assertEqual(event["tool_call_id"], "rec-1")
        self.assertEqual(event["tool"], "terminal")
        self.assertEqual(event["bytes"], len(body.encode("utf-8")))
        self.assertEqual(event["digest_bytes"], len(out.encode("utf-8")))
        self.assertEqual(event["path"], path)

        PKG.post_tool_call(
            tool_name="read_file", args={"file_path": "cache/spillover/" + Path(path).name},
            session_id="sess-r", tool_call_id="rec-2", result="unused",
        )
        rows = self.usage_rows()
        self.assertEqual(len(rows), 2)
        back = rows[1]
        self.assertEqual(set(back), {"ts", "event", "session_id", "tool", "path"})
        self.assertEqual(back["event"], "readback")
        self.assertEqual(back["tool"], "read_file")
        self.assertEqual(back["path"], path)
        raw = self.usage_file.read_text(encoding="utf-8")
        self.assertNotIn("SECRET_BODY_TOKEN", raw)
        self.assertNotIn("zzzzzz", raw)

        PKG.post_tool_call(tool_name="terminal", args={"command": "echo hi"}, session_id="sess-r")
        self.assertEqual(len(self.usage_rows()), 2)

    def test_concurrent_append_all_lines_valid(self):
        errors = []

        def worker(worker_id):
            try:
                for i in range(100):
                    DIGEST.append_event({
                        "ts": DIGEST.now_iso(), "event": "digest", "session_id": "s",
                        "tool_call_id": f"{worker_id}-{i}", "tool": "terminal",
                        "bytes": 20000, "digest_bytes": 4000, "path": f"/tmp/{worker_id}-{i}.txt",
                    })
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        lines = self.usage_file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 800)
        ids = set()
        for line in lines:
            row = json.loads(line)
            self.assertEqual(row["event"], "digest")
            ids.add(row["tool_call_id"])
        self.assertEqual(len(ids), 800)


class RegistrationTests(DigestTestCase):
    def test_register_exposes_hooks_and_hook_path_works(self):
        ctx = FakeCtx()
        PKG.register(ctx)
        self.assertEqual(
            set(ctx.hooks),
            {"transform_tool_result", "post_tool_call", "pre_llm_call", "on_session_start"},
        )
        hook = ctx.hooks["transform_tool_result"]
        result = "payload " + "q" * 20000
        out = hook(tool_name="mcp__hermes__terminal", args={}, result=result,
                   tool_call_id="reg-1", session_id="s-reg", status="ok")
        self.assertIsInstance(out, str)
        self.assertIn("[output-digest] terminal", out)
        path = self.path_from(out)
        ctx.hooks["post_tool_call"](tool_name="read_file", args={"path": Path(path).name},
                                    session_id="s-reg", tool_call_id="reg-2")
        events = [row["event"] for row in self.usage_rows()]
        self.assertEqual(events, ["digest", "readback"])


class Stage2Tests(DigestTestCase):
    def test_lf_only_line_numbers_and_progress_error_excerpt(self):
        lines = []
        for i in range(1, 301):
            if i == 123:
                lines.append("progress 0123\r" + "x" * 350 + " ERROR_LATE_TOKEN tail")
            else:
                lines.append(f"progress {i:04d}\rline\u2028part {i} " + "p" * 40)
        text = "\n".join(lines)
        self.assertGreater(len(text.encode()), 16384)
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertIn("300 lines", out.split("\n")[0])
        saved_path = Path(self.path_from(out))
        saved = saved_path.read_bytes().decode("utf-8")
        self.assertEqual(saved, text)
        saved_lines = saved.split("\n")
        self.assertEqual(len(saved_lines), 300)
        hits = re.findall(r"^L(\d+): (.*)$", out, re.M)
        self.assertEqual(len(hits), 1)
        lineno, body = hits[0]
        self.assertEqual(int(lineno), 123)
        self.assertIn("ERROR_LATE_TOKEN", body)
        self.assertLessEqual(len(body), 200)
        self.assertEqual(saved_lines[int(lineno) - 1], lines[122])
        self.assertIn(body, lines[122])

    def test_clip_fills_budget_after_short_lines(self):
        text = "head short\n" * 5 + "あ" * 7000 + "\n" + "tail short\n" * 5
        out = self.transform(text)
        self.assertIsNotNone(out)
        head = out.split("--- first 2000 bytes ---\n", 1)[1].split("\n--- last 2000 bytes ---", 1)[0]
        tail = out.split("--- last 2000 bytes ---\n", 1)[1].split("\nRead only", 1)[0]
        self.assertGreaterEqual(len(head.encode("utf-8")), 1900)
        self.assertLessEqual(len(head.encode("utf-8")), 2000)
        self.assertGreaterEqual(len(tail.encode("utf-8")), 1900)
        self.assertLessEqual(len(tail.encode("utf-8")), 2000)
        self.assertIn("あ", head)
        self.assertIn("あ", tail)
        self.assertNotIn("\ufffd", out)

    def test_long_line_warning_and_shell_quoted_path(self):
        text = "a" * 20000
        out = self.transform(text)
        self.assertIsNotNone(out)
        self.assertEqual(Path(self.path_from(out)).read_bytes(), text.encode("utf-8"))
        self.assertIn("Long lines are cut at 2000 bytes", out)
        self.assertIn("tail -c +<start_byte>", out)
        self.assertIn("head -c <length>", out)
        self.assertIn(shlex.quote(self.path_from(out)), out)
        self.assertIn("search_files", out)

        spaced = DIGEST.build_digest("terminal", "a" * 5000, "/tmp/a b/c.txt")
        self.assertIn(shlex.quote("/tmp/a b/c.txt"), spaced)

        short_lines = "\n".join("b" * 500 for _ in range(50))
        out2 = self.transform(short_lines)
        self.assertIsNotNone(out2)
        self.assertNotIn("tail -c +", out2)

    def test_json_multi_long_values_try_smaller_budgets_before_whole_save(self):
        values = []
        for i in range(10):
            tag = chr(65 + i)
            values.append(
                f"val{tag}\nerror one {tag}\n" + "z" * 5000
                + f"\nerror two {tag}\nerror three {tag}\nerror four {tag}\nerror five {tag}\nEND"
            )
        obj = {f"k{i}": value for i, value in enumerate(values)}
        result = json.dumps(obj)
        self.assertGreater(len(result.encode()), 16384)
        with mock.patch.object(DIGEST, "save_text", wraps=DIGEST.save_text) as save:
            out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        for i, value in enumerate(values):
            digest_text = parsed[f"k{i}"]
            self.assertIn("first 300 bytes", digest_text)
            self.assertIn("last 300 bytes", digest_text)
            self.assertEqual(len(re.findall(r"^L\d+: ", digest_text, re.M)), 2)
            self.assertEqual(Path(self.path_from(digest_text)).read_text(encoding="utf-8"), value)
        self.assertEqual(save.call_count, 10)
        files = list(self.spill_dir.glob("digest-*.txt"))
        self.assertEqual(len(files), 10)
        self.assertFalse(any(p.read_text(encoding="utf-8").startswith("{\n") for p in files))

    def test_untrusted_warning_for_external_tools(self):
        text = "data " * 4000
        tools = [
            "web_search", "web_extract", "browser_navigate",
            "mcp__hermes__browser_click", "mcp_remote_tool", "mcp__hermes__mcp_remote_tool",
        ]
        for index, tool in enumerate(tools):
            with self.subTest(tool=tool):
                out = self.transform(text, tool=tool, tool_call_id=f"untrusted-{index}")
                self.assertIsNotNone(out)
                self.assertIn(DIGEST.UNTRUSTED_LINE, out)
        for tool in ("terminal", "execute_code"):
            with self.subTest(tool=tool):
                out = self.transform(text, tool=tool, tool_call_id=f"trusted-{tool}")
                self.assertIsNotNone(out)
                self.assertNotIn(DIGEST.UNTRUSTED_LINE, out)
        json_out = self.transform(
            json.dumps({"output": text}), tool="web_search", tool_call_id="untrusted-json"
        )
        self.assertIsNotNone(json_out)
        self.assertIn(DIGEST.UNTRUSTED_LINE, json.loads(json_out)["output"])

    def test_existing_spill_dir_permissions_preserved(self):
        self.spill_dir.mkdir(parents=True)
        os.chmod(self.spill_dir, 0o755)
        out = self.transform("a" * 20000)
        self.assertIsNotNone(out)
        self.assertEqual(stat.S_IMODE(self.spill_dir.stat().st_mode), 0o755)
        files = list(self.spill_dir.glob("digest-*.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(files[0].stat().st_mode), 0o600)

    def test_full_output_path_over_20mb_uses_normal_save(self):
        full = self.home / "huge.log"
        with open(full, "wb") as stream:
            stream.truncate(DIGEST.MAX_READ_BYTES + 1)
        output = "z" * 20000
        result = json.dumps({"output": output, "exit_code": 0, "full_output_path": str(full)})
        out = self.transform(result)
        self.assertIsNotNone(out)
        parsed = json.loads(out)
        digest_text = parsed["output"]
        path = Path(self.path_from(digest_text))
        self.assertEqual(path.parent, self.spill_dir)
        self.assertNotEqual(path, full)
        self.assertNotIn(str(full), digest_text)
        self.assertEqual(path.read_text(encoding="utf-8"), output)


if __name__ == "__main__":
    unittest.main()
