"""zh-sanitize rewrites only Qwen replies and leaves code untouched."""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location(
        "_zh_sanitize_under_test", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)],
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plugin = load()


class ZhSanitizeTest(unittest.TestCase):
    def test_phrase_and_char_replacement(self):
        out = plugin.transform(response_text="这样方法で组の数据を見ます", model="qwen4-35b-a3b")
        self.assertEqual(out, "このような方法で組のデータを見ます")

    def test_non_qwen_model_passes_through(self):
        self.assertIsNone(plugin.transform(response_text="这样", model="claude-opus-5-5"))

    def test_clean_text_returns_none(self):
        self.assertIsNone(plugin.transform(response_text="普通の日本語です。", model="Qwen3"))

    def test_code_is_protected(self):
        text = "数据を見る\n```python\nprint('数据')\n```\n`数据` と 数据"
        out = plugin.transform(response_text=text, model="qwen")
        self.assertEqual(out, "データを見る\n```python\nprint('数据')\n```\n`数据` と データ")

    def test_contextual_only_with_simplified_on_line(self):
        self.assertIsNone(plugin.transform(response_text="可以です", model="qwen"))
        self.assertEqual(plugin.transform(response_text="可以这样", model="qwen"), "可能このような")

    def test_register_uses_documented_surfaces(self):
        calls = []

        class Ctx:
            def register_hook(self, name, cb, **kw):
                calls.append(("hook", name, cb))

            def register_system_prompt_section(self, id, content, **kw):
                calls.append(("section", id, content))

        plugin.register(Ctx())
        self.assertEqual(calls, [
            ("section", plugin.SECTION_ID, plugin.system_section),
            ("hook", "pre_llm_call", plugin.pre_llm_call),
            ("hook", "transform_llm_output", plugin.transform),
        ])

    def test_section_only_for_qwen_sessions(self):
        self.assertEqual(plugin.system_section({"model": "claude-opus-5-5", "session_id": "c1"}), "")
        self.assertEqual(plugin.system_section({"model": "qwen4-35b-a3b", "session_id": "q1"}),
                         plugin.INSTRUCTION)

    def test_started_on_qwen_gets_no_per_turn_duplicate(self):
        plugin.system_section({"model": "qwen4-35b-a3b", "session_id": "q2"})
        self.assertIsNone(plugin.pre_llm_call(session_id="q2", model="qwen4-35b-a3b"))

    def test_switched_to_qwen_without_rebuild_gets_per_turn_instruction(self):
        plugin.system_section({"model": "claude-opus-5-5", "session_id": "s1"})
        self.assertIsNone(plugin.pre_llm_call(session_id="s1", model="claude-opus-5-5"))
        self.assertEqual(plugin.pre_llm_call(session_id="s1", model="qwen4-35b-a3b"),
                         plugin.INSTRUCTION)

    def test_rebuild_after_switch_tracks_latest_render(self):
        plugin.system_section({"model": "claude-opus-5-5", "session_id": "s2"})
        plugin.system_section({"model": "qwen4-35b-a3b", "session_id": "s2"})
        self.assertIsNone(plugin.pre_llm_call(session_id="s2", model="qwen4-35b-a3b"))
        plugin.system_section({"model": "claude-opus-5-5", "session_id": "s2"})
        self.assertEqual(plugin.pre_llm_call(session_id="s2", model="qwen4-35b-a3b"),
                         plugin.INSTRUCTION)

    def test_unknown_session_on_qwen_gets_instruction(self):
        self.assertEqual(plugin.pre_llm_call(session_id="r1", model="qwen4-35b-a3b"), plugin.INSTRUCTION)


if __name__ == "__main__":
    unittest.main()
