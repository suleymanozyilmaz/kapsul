"""Model listing against a fake local gateway (plain HTTP on loopback; no real network)."""
import io
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from helpers import IsolatedTest

from kapsul import cli, config, evren


class FakeGateway(BaseHTTPRequestHandler):
    body = {"object": "list", "data": [{"id": "deepseek-v4.1-flash"}, {"id": "qwen3-coder"}, {"id": "deepseek-v4.1-flash"}]}
    seen = []

    def do_GET(self):
        FakeGateway.seen.append((self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer good":
            self.send_response(401)
            payload = {"error": {"message": "API anahtarı geçersiz", "type": "authentication_error"}}
        else:
            self.send_response(200)
            payload = FakeGateway.body
        data = json.dumps(payload).encode()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class GatewayTest(IsolatedTest):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeGateway)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()


class ListModelsTests(GatewayTest):
    def test_lists_sorted_unique_ids_with_bearer(self):
        self.assertEqual(evren.list_models(self.url, "good"), ["deepseek-v4.1-flash", "qwen3-coder"])
        self.assertEqual(FakeGateway.seen[-1], ("/v1/models", "Bearer good"))

    def test_anthropic_list_format(self):
        old = FakeGateway.body
        FakeGateway.body = {"data": [{"type": "model", "id": "m-b", "display_name": "B"}, {"id": "m-a"}],
                            "has_more": False}
        try:
            self.assertEqual(evren.list_models(self.url, "good"), ["m-a", "m-b"])
        finally:
            FakeGateway.body = old

    def test_auth_error_message(self):
        with self.assertRaisesRegex(evren.GatewayError, "HTTP 401: API anahtarı geçersiz"):
            evren.list_models(self.url, "bad")

    def test_unreachable(self):
        with self.assertRaises(evren.GatewayError):
            evren.list_models("http://127.0.0.1:1", "good", timeout=2)


class PickTests(unittest.TestCase):
    models = ["a", "b", "c"]

    def test_pick(self):
        self.assertEqual(evren.pick(self.models, "b", ""), "b")
        self.assertEqual(evren.pick(self.models, "b", "3"), "c")
        self.assertEqual(evren.pick(self.models, "b", " other-model "), "other-model")
        self.assertEqual(evren.pick([], "b", "typed"), "typed")
        with self.assertRaises(ValueError):
            evren.pick(self.models, "b", "4")


class CliModelTests(GatewayTest):
    def setUp(self):
        super().setUp()
        os.environ["EVREN_API_KEY"] = "good"
        self.base = mock.patch.object(config.Config, "base_url", property(lambda c: self.url))
        self.base.start()

    def tearDown(self):
        self.base.stop()
        super().tearDown()

    def test_models_command_marks_default(self):
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["models"]), 0)
        self.assertEqual(out.getvalue().splitlines(), ["* deepseek-v4.1-flash", "  qwen3-coder"])

    def test_init_menu_picks_by_number(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", side_effect=["9", "2", ""]):   # 9 is out of range: asked again; Enter keeps the limit
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().model, "qwen3-coder")

    def test_init_menu_enter_keeps_default(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", return_value=""):
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().model, config.DEFAULT_MODEL)

    def test_init_model_flag_skips_menu(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", side_effect=AssertionError("no prompt expected")):
            self.assertEqual(cli.main(["init", "--model", "qwen3-coder", "--daily-quota", "0"]), 0)
        self.assertEqual(config.load().model, "qwen3-coder")

    def test_init_falls_back_to_typing_when_listing_fails(self):
        os.environ["EVREN_API_KEY"] = "bad"
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", side_effect=["typed-model", "25.000.000"]):
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().model, "typed-model")
        self.assertEqual(config.load().daily_quota, 25_000_000)

    def test_init_quota_asked_again_on_bad_input(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", side_effect=["", "çok", "25000000"]):
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().daily_quota, 25_000_000)


if __name__ == "__main__":
    unittest.main()
