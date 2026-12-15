import importlib.util
from pathlib import Path
import sys
import unittest

spec = importlib.util.spec_from_file_location('sites_delivery_test', Path(__file__).with_name('__init__.py'),
                                                submodule_search_locations=[str(Path(__file__).parent)])
plugin = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = plugin
spec.loader.exec_module(plugin)


class FailureNoticeTests(unittest.TestCase):
    def test_actual_hermes_notices(self):
        from cron import scheduler_failure_copy as c
        notice_functions = {name for name, value in vars(c).items() if name.endswith('_notice') and callable(value)}
        self.assertEqual(notice_functions, {'provider_failure_notice', 'generic_failure_notice',
                         'delivery_failed_notice', 'script_timeout_notice', 'inactivity_notice',
                         'script_failed_notice', 'source_failure_notice', 'blocked_config_notice'})
        name, job_id = "Test 'quoted' job", "job-123"
        cases = {
            "provider_failure_notice": c.provider_failure_notice(name, job_id, "timeout", backup_provider_phrase="Retry."),
            "generic_failure_notice": c.generic_failure_notice(name, job_id, "broken"),
            "delivery_failed_notice": c.delivery_failed_notice(name, job_id, "broken"),
            "delivery_failed_notice_uncertain": c.delivery_failed_notice(name, job_id, "broken", uncertain=True),
            "script_timeout_notice": c.script_timeout_notice(name, job_id),
            "inactivity_notice": c.inactivity_notice(name, job_id),
            "script_failed_notice": c.script_failed_notice(name, job_id),
            "source_failure_notice": c.source_failure_notice(name, job_id, "Script exited with code 1"),
            "source_timeout_notice": c.source_failure_notice(name, job_id, "Script timed out after 10s"),
        }
        for label, text in cases.items():
            with self.subTest(label=label):
                self.assertIsInstance(text, str)
                self.assertTrue(plugin.is_failure_notice(text), text)
                wrapped = f"Cronjob Response: {name}\n(job_id: {job_id})\n-------------\n\n{text}\n\nfooter"
                self.assertTrue(plugin.is_failure_notice(wrapped), wrapped)
        self.assertFalse(plugin.is_failure_notice(c.blocked_config_notice(name, "bad config")))

    def test_notices_are_anchored(self):
        for text in ("ok", "prefix ⚠️ Cron 'test' failed: x", "⚠️ Cron 'test' passed"):
            self.assertFalse(plugin.is_failure_notice(text))
