import importlib.util
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import threading
import unittest

spec = importlib.util.spec_from_file_location("sites_transport", Path(__file__).with_name("transport.py"))
transport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transport)


class Handler(BaseHTTPRequestHandler):
    status = 201
    items = []
    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).items.append((self.path, self.headers, raw))
        body = b'{"id":"test-id"}'
        self.send_response(type(self).status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass


class ActivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/activity/api/deliver"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def setUp(self):
        Handler.status = 201
        Handler.items = []

    def payload(self, **changes):
        result = {"source": "cron", "profile": "default", "job_id": "42", "job_name": "Job",
                  "run_at": "2026-01-01T00:00:00+00:00", "failure": False, "text": "hello"}
        result.update(changes)
        return result

    def test_success(self):
        payload = self.payload()
        self.assertEqual(transport.post(payload, self.url), "test-id")
        path, headers, body = Handler.items[0]
        self.assertEqual(path, "/activity/api/deliver")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["X-Activity-Action"], "deliver")
        self.assertEqual(json.loads(body), payload)

    def test_failure_payload(self):
        payload = self.payload(failure=True)
        transport.post(payload, self.url)
        self.assertTrue(json.loads(Handler.items[0][2])["failure"])

    def test_multibyte_and_json_escaping_truncated(self):
        text = ('日本語"\\\n' * 20000)
        transport.post(self.payload(text=text), self.url)
        body = Handler.items[0][2]
        self.assertLessEqual(len(body), 65536)
        data = json.loads(body)
        self.assertTrue(data["truncated"])
        self.assertTrue(text.startswith(data["text"]))
        self.assertLess(len(data["text"]), len(text))

    def test_server_500(self):
        Handler.status = 500
        with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
            transport.post(self.payload(), self.url)

    def test_connection_failure(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        with self.assertRaisesRegex(RuntimeError, "connection failed"):
            transport.post(self.payload(), f"http://127.0.0.1:{port}/")

    def test_reject_remote(self):
        with self.assertRaises(ValueError):
            transport.post(self.payload(), "http://example.com/")

    def test_metadata_too_large(self):
        with self.assertRaises(ValueError):
            transport.encode_payload(self.payload(job_name="a" * 65536))


if __name__ == "__main__":
    unittest.main()
