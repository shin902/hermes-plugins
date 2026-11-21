import importlib.util
import json
import os
import signal
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('host_exec_plugin', ROOT / '__init__.py',
                                              submodule_search_locations=[str(ROOT)])
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
from host_exec_plugin import host_exec as plugin, human_approval


class HostExecTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix='host-exec-home-')
        self.helper = types.ModuleType('hermes_constants')
        self.helper.get_hermes_home = lambda: self.home
        self.modules = mock.patch.dict(sys.modules, {'hermes_constants': self.helper})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.env = mock.patch.dict(os.environ, {k: '' for k in human_approval.AUTO_APPROVE_ENV})
        self.env.start()
        self.addCleanup(self.env.stop)
        plugin._gate.clear()

    def grant(self, args):
        key = plugin._pre_tool_call('host_exec', args)['rule_key']
        plugin._post_approval_response(pattern_key='plugin_rule:' + key, choice='once', surface='cli')

    def run_command(self, **args):
        self.grant(args)
        return json.loads(plugin.handle(args))

    def test_command_cwd_environment_and_exit(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {'HOST_EXEC_TEST': 'inherited'}):
            result = self.run_command(command='pwd; printf "$HOST_EXEC_TEST"; printf err >&2; exit 7', cwd=directory)
        self.assertEqual(result['stdout'], directory + '\ninherited')
        self.assertEqual(result['stderr'], 'err')
        self.assertEqual(result['exit_code'], 7)
        self.assertFalse(result['timed_out'])
        self.assertFalse(result['truncated'])

    def test_default_cwd_and_timeout(self):
        with mock.patch.object(plugin.subprocess, 'Popen', wraps=plugin.subprocess.Popen) as popen:
            result = self.run_command(command='pwd')
        self.assertEqual(result['stdout'].strip(), self.home)
        self.assertEqual(popen.call_args.kwargs['cwd'], self.home)
        self.assertEqual(plugin.SCHEMA['parameters']['properties']['timeout']['default'], 180)

    def test_output_bounded_and_drained(self):
        result = self.run_command(command="python3 -c 'import sys;sys.stdout.write(\"x\"*200000);sys.stderr.write(\"y\"*200000)'", cwd='/tmp', timeout=5)
        self.assertEqual(result['exit_code'], 0)
        self.assertEqual(len(result['stdout']), plugin.OUTPUT_LIMIT)
        self.assertEqual(len(result['stderr']), plugin.OUTPUT_LIMIT)
        self.assertTrue(result['truncated'])
        self.assertFalse(result['timed_out'])

    def test_timeout_and_pipe_holding_descendant(self):
        for command, parent_exit in [('sleep 30', False), ('sleep 30 & exit 0', True)]:
            with self.subTest(command=command):
                start = time.monotonic()
                result = self.run_command(command=command, cwd='/tmp', timeout=1)
                self.assertLess(time.monotonic() - start, 4)
                self.assertTrue(result['timed_out'])
                self.assertFalse(result['retry_safe'])
                self.assertEqual(result['exit_code'], 0 if parent_exit else -signal.SIGKILL)

    def test_timeout_kills_pipe_holding_descendant(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / 'pid'
            result = self.run_command(command=f'sleep 30 & echo $! > {pid_file}; exit 0', cwd=directory, timeout=1)
            self.assertTrue(result['timed_out'])
            pid = int(pid_file.read_text())
            # A killed orphan may remain a zombie until its new parent reaps it.
            for _ in range(50):
                status = Path(f'/proc/{pid}/stat')
                if not status.exists() or status.read_text().split()[2] == 'Z':
                    break
                time.sleep(0.02)
            else:
                self.fail('descendant is still running')

    def test_invalid_inputs(self):
        for args in [{}, {'command': ''}, {'command': 'x\0'}, {'command': 1},
                     {'command': 'true', 'cwd': 'relative'}, {'command': 'true', 'cwd': None},
                     {'command': 'true', 'timeout': True}, {'command': 'true', 'timeout': 0},
                     {'command': 'true', 'timeout': 601}, {'command': 'true', 'extra': 1}]:
            with self.subTest(args=args):
                self.grant(args)
                self.assertIn('error', json.loads(plugin.handle(args)))

    def test_any_profile_home_is_accepted(self):
        for home in (tempfile.mkdtemp(prefix='other-'), tempfile.mkdtemp(prefix='another-')):
            self.helper.get_hermes_home = lambda home=home: home
            result = self.run_command(command='pwd')
            self.assertNotIn('error', result)
            self.assertEqual(result['stdout'].strip(), home)

    def test_registration_and_approval(self):
        ctx = mock.Mock()
        plugin.register(ctx)
        ctx.register_hook.assert_any_call('pre_tool_call', plugin._pre_tool_call)
        ctx.register_hook.assert_any_call('post_approval_response', plugin._post_approval_response)
        self.assertEqual(ctx.register_tool.call_args.kwargs['name'], 'host_exec')
        self.assertIs(ctx.register_tool.call_args.kwargs['handler'], plugin.handle)
        a = plugin._pre_tool_call('host_exec', {'command': 'pwd'})
        b = plugin._pre_tool_call('host_exec', {'command': 'pwd'})
        self.assertEqual(a['action'], 'approve')
        self.assertIn('pwd', a['message'])
        self.assertNotEqual(a['rule_key'], b['rule_key'])
        self.assertIsNone(plugin._pre_tool_call('terminal', {}))

    def write_config(self, text):
        Path(self.home, 'config.yaml').write_text(text, encoding='utf-8')

    def test_blocks_when_hermes_would_auto_approve(self):
        clean = {k: '' for k in human_approval.AUTO_APPROVE_ENV}
        self.write_config('approvals: [\n')
        result = plugin._pre_tool_call('host_exec', {'command': 'pwd'})
        self.assertEqual(result['action'], 'block')
        self.assertIn('Not run', result['message'])
        self.write_config('approvals:\n  mode: smart\n')
        for name in human_approval.AUTO_APPROVE_ENV:
            with self.subTest(env=name), mock.patch.dict(os.environ, {**clean, name: '1'}):
                self.assertEqual(plugin._pre_tool_call('host_exec', {'command': 'pwd'})['action'], 'block')

    def test_runs_without_approval_when_approvals_off(self):
        for config in ['approvals:\n  mode: "off"\n', 'approvals:\n  mode: off\n']:
            for env in [{}, {'HERMES_CRON_SESSION': '1'}, {'HERMES_YOLO_MODE': '1'}]:
                with self.subTest(config=config, env=env), mock.patch.dict(os.environ, env):
                    self.write_config(config)
                    args = {'command': 'echo ran-unattended'}
                    self.assertIsNone(plugin._pre_tool_call('host_exec', args))
                    result = json.loads(plugin.handle(args))
                    self.assertEqual(result['stdout'].strip(), 'ran-unattended')
                    self.assertEqual(result['exit_code'], 0)

    def test_asks_a_human_in_manual_and_smart_mode(self):
        clean = {k: '' for k in human_approval.AUTO_APPROVE_ENV}
        for config in ['approvals:\n  mode: smart\n', 'approvals:\n  mode: manual\n', 'model: x\n']:
            with self.subTest(config=config), mock.patch.dict(os.environ, clean):
                self.write_config(config)
                self.assertEqual(plugin._pre_tool_call('host_exec', {'command': 'pwd'})['action'], 'approve')

    def test_handler_refuses_without_a_recorded_human_yes(self):
        args = {'command': 'echo should-not-run'}
        # YOLO / approvals off: the gate approves without a prompt, so no post hook fires.
        plugin._pre_tool_call('host_exec', args)
        result = json.loads(plugin.handle(args))
        self.assertIsNone(result['exit_code'])
        self.assertIn('Not run', result['error'])
        self.assertEqual(result['stdout'], '')

    def test_non_human_answers_do_not_grant(self):
        args = {'command': 'echo x'}
        for choice, by in [('deny', ''), ('timeout', ''), ('cancelled', ''), ('smart_approve', 'aux_llm'),
                           ('once', 'aux_llm')]:
            with self.subTest(choice=choice, by=by):
                key = plugin._pre_tool_call('host_exec', args)['rule_key']
                plugin._post_approval_response(pattern_key='plugin_rule:' + key, choice=choice, decided_by=by)
                self.assertIn('error', json.loads(plugin.handle(args)))

    def test_grant_is_single_use_and_bound_to_args(self):
        self.grant({'command': 'echo a'})
        self.assertIn('error', json.loads(plugin.handle({'command': 'echo b'})))
        self.assertEqual(json.loads(plugin.handle({'command': 'echo a'}))['stdout'].strip(), 'a')
        self.assertIn('error', json.loads(plugin.handle({'command': 'echo a'})))

    def test_unknown_rule_key_does_not_grant(self):
        plugin._post_approval_response(pattern_key='plugin_rule:host_exec:forged', choice='once')
        self.assertIn('error', json.loads(plugin.handle({'command': 'echo x'})))


if __name__ == '__main__':
    unittest.main()
