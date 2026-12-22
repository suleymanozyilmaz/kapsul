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
    # the real /v1/quota response, as the Evren gateway returned it on 2026-12-22
    quota = {"used_tokens": 0, "cap": 2500000, "window_minutes": 5, "reset_at": "2026-12-22T12:46:00+00:00",
             "usage_ratio": 0.0, "level": "ok", "held_cr": "0", "remaining_cr": "1079.9098",
             "daily_used_tokens": 48751, "daily_limit_tokens": 25000000, "daily_remaining_tokens": 24951249,
             "daily_reset_at": "2026-12-23T00:00:00Z", "concurrent_requests": 0, "concurrency_limit": 8,
             "model": None, "model_concurrent_requests": None, "model_concurrency_limit": None,
             "fair_share_active": None}

    def do_GET(self):
        FakeGateway.seen.append((self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer good":
            self.send_response(401)
            payload = {"error": {"message": "API anahtarı geçersiz", "type": "authentication_error"}}
        elif self.path == "/v1/quota":
            if FakeGateway.quota is None:
                self.send_response(404)
                payload = {"error": {"message": "Not Found"}}
            else:
                self.send_response(200)
                payload = FakeGateway.quota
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
        old, FakeGateway.quota = FakeGateway.quota, None      # platform does not answer: the limit is asked
        self.addCleanup(setattr, FakeGateway, "quota", old)
        with mock.patch.object(sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", side_effect=["", "çok", "25000000"]):
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().daily_quota, 25_000_000)


class QuotaTests(GatewayTest):
    def setUp(self):
        super().setUp()
        os.environ["EVREN_API_KEY"] = "good"
        self.base = mock.patch.object(config.Config, "base_url", property(lambda c: self.url))
        self.base.start()
        self._real = FakeGateway.quota

    def tearDown(self):
        FakeGateway.quota = self._real
        self.base.stop()
        super().tearDown()

    def test_parses_real_response(self):
        q = evren.get_quota(self.url, "good")
        self.assertEqual((q["daily_used"], q["daily_limit"], q["daily_remaining"]), (48751, 25_000_000, 24_951_249))
        self.assertEqual(q["daily_reset"].isoformat(), "2026-12-23T00:00:00+00:00")
        self.assertEqual((q["window_cap"], q["window_minutes"], q["concurrency_limit"]), (2_500_000, 5, 8))
        self.assertAlmostEqual(q["credits_remaining"], 1079.9098)
        lines = evren.describe_quota(q)
        self.assertIn("today 48,751 / 25,000,000 tokens (0.2%), 24,951,249 left", lines[0])
        self.assertIn("credits remaining: 1,079.91", lines)

    def test_bad_token_and_unknown_shape(self):
        with self.assertRaises(evren.GatewayError):
            evren.get_quota(self.url, "bad")
        FakeGateway.quota = {"something": "else"}
        with self.assertRaises(evren.GatewayError):
            evren.get_quota(self.url, "good")

    def test_usage_shows_platform_numbers(self):
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["usage"]), 0)
        self.assertIn("Evren platform (live):", out.getvalue())
        self.assertIn("24,951,249 left", out.getvalue())
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            cli.main(["usage", "--offline"])
        self.assertNotIn("platform (live)", out.getvalue())

    def test_usage_falls_back_when_quota_missing(self):
        FakeGateway.quota = None
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["usage"]), 0)
        self.assertIn("quota not available (HTTP 404", out.getvalue())

    def test_init_takes_limit_from_platform(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", return_value=""):
            self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().daily_quota, 25_000_000)


if __name__ == "__main__":
    unittest.main()
