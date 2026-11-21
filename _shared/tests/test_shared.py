"""Direct checks for the shared modules. The Jev transport's full behavior is covered
by session-title-status/test_jev.py."""

import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import atomic_json
import direct_http
import env_file
import jev_client


class AtomicJsonTests(unittest.TestCase):
    def test_replaces_the_file_and_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'nested/state.json'
            atomic_json.write_json(path, {'a': 1})
            atomic_json.write_json(path, {'名前': '値'})
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'名前': '値'})
            self.assertEqual([p.name for p in path.parent.iterdir()], ['state.json'])

    def test_private_sets_owner_only_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private/state.json'
            atomic_json.write_json(path, {}, private=True)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)


class EnvFileTests(unittest.TestCase):
    def value(self, text, name='KEY'):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env'
            path.write_text(text, encoding='utf-8')
            return env_file.env_file_value(path, name)

    def test_reads_plain_quoted_and_exported_values(self):
        self.assertEqual(self.value('OTHER=1\nKEY=abc\n'), 'abc')
        self.assertEqual(self.value('KEY="a b"\n'), 'a b')
        self.assertEqual(self.value("export KEY = 'abc'\n"), 'abc')

    def test_missing_empty_or_unreadable_is_none(self):
        self.assertIsNone(self.value('KEY=\n'))
        self.assertIsNone(self.value('OTHER=1\nXKEY=1\nKEYS=1\n'))
        self.assertIsNone(env_file.env_file_value(Path('/nonexistent/.env'), 'KEY'))

    def test_name_is_matched_literally(self):
        self.assertIsNone(self.value('AxB=1\n', name='A.B'))


class DirectHttpTests(unittest.TestCase):
    def test_no_proxy_and_redirects_refused(self):
        opener = direct_http.direct_opener()
        handlers = {type(handler).__name__: handler for handler in opener.handlers}
        self.assertIn('NoRedirect', handlers)
        self.assertNotIn('ProxyHandler', handlers)  # the environment's proxies are not used
        with self.assertRaises(ValueError):
            handlers['NoRedirect'].redirect_request(None, None, 302, 'Found', {}, 'http://example.invalid/')


class JevClientTests(unittest.TestCase):
    OPTIONS = ('yes', 'no')

    def answer(self, **changes):
        answer = {'type': 'choice', 'choice': 'yes', 'confidence': 0.9,
                  'probabilities': {'yes': 0.9, 'no': 0.1}, **changes}
        return {'answers': {'q': answer}}

    def test_valid_answer(self):
        self.assertEqual(jev_client.parse_choice(self.answer(), 'q', self.OPTIONS),
                         ('yes', 0.9, {'yes': 0.9, 'no': 0.1}))

    def test_invalid_answers_are_rejected(self):
        bad = [{}, {'answers': {}}, self.answer(type='text'), self.answer(choice='maybe'),
               self.answer(probabilities={'yes': 1.0}), self.answer(probabilities={'yes': True, 'no': 0}),
               self.answer(probabilities={'yes': 0.5, 'no': 0.1}), self.answer(confidence=True),
               self.answer(confidence=float('nan')), self.answer(confidence=1.5)]
        for response in bad:
            with self.subTest(response=response), self.assertRaises(jev_client.JevError):
                jev_client.parse_choice(response, 'q', self.OPTIONS)

    def test_request_that_cannot_be_encoded_never_reaches_the_network(self):
        with self.assertRaises(ValueError):
            jev_client.post({'x': float('nan')}, 'key')


if __name__ == '__main__':
    unittest.main()
