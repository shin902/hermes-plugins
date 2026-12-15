import asyncio
import datetime
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('sites_sender_test', Path(__file__).with_name('__init__.py'),
                                              submodule_search_locations=[str(Path(__file__).parent)])
plugin = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = plugin
spec.loader.exec_module(plugin)


class ServerHandler(BaseHTTPRequestHandler):
    items = []
    status = 201
    def do_POST(self):
        self.items.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        out = b'{"id":"fake-id"}'
        self.send_response(self.status)
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    def log_message(self, format, *args):
        pass


class Context:
    execution = None
    def register_platform(self, **entry):
        self.entry = entry
    def current_cron_execution(self):
        return self.execution


class SenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), ServerHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def setUp(self):
        ServerHandler.items = []
        ServerHandler.status = 201
        self.ctx = Context()
        plugin.register(self.ctx)
        self.env = patch.dict(os.environ, {'SITES_DELIVERY_URL': f'http://127.0.0.1:{self.server.server_port}/activity/api/deliver'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def send(self, text):
        return asyncio.run(self.ctx.entry['standalone_sender_fn'](None, 'activity', text))

    def test_cron_success(self):
        self.ctx.execution = SimpleNamespace(job_id='42', job_name='task', profile='default', started_at='2026-01-01T00:00:00Z')
        result = self.send('Cronjob Response: task\n(job_id: 42)\n-------------\n\nhello\n\n'
                           'To stop or manage this job, send me a new message (e.g. "stop reminder task").')
        self.assertEqual(result['message_id'], 'fake-id')
        item = dict(ServerHandler.items[0])
        run_at = datetime.datetime.fromisoformat(item.pop('run_at'))
        # Delivery time (the output file is named when the run ends), not the start time.
        self.assertLess(abs((datetime.datetime.now().astimezone() - run_at).total_seconds()), 60)
        self.assertEqual(item, {'source': 'cron', 'job_id': '42', 'job_name': 'task',
                                'profile': 'default', 'failure': False, 'text': 'hello'})

    def test_cron_failure(self):
        self.ctx.execution = SimpleNamespace(job_id='42', job_name='task', profile='default', started_at=None)
        self.send("⚠️ Cron 'task' failed: script")
        self.assertTrue(ServerHandler.items[0]['failure'])

    def test_message(self):
        self.send('hello')
        self.assertEqual(ServerHandler.items[0]['source'], 'message')
        self.assertIsNone(ServerHandler.items[0]['job_id'])
        self.assertIsNone(ServerHandler.items[0]['run_at'])

    def test_errors_propagate(self):
        ServerHandler.status = 500
        with self.assertRaisesRegex(RuntimeError, 'HTTP 500'):
            self.send('not for logs')
