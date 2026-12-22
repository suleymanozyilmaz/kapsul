import datetime
import json
import os
import unittest

from helpers import IsolatedTest

from kapsul import paths, quota


class QuotaDayTests(unittest.TestCase):
    def test_reset_hour(self):
        d = datetime.datetime
        self.assertEqual(quota.quota_day("03:00", d(2026, 5, 2, 2, 59)), "2026-05-01")
        self.assertEqual(quota.quota_day("03:00", d(2026, 5, 2, 3, 0)), "2026-05-02")
        self.assertEqual(quota.quota_day("00:00", d(2026, 5, 2, 0, 0)), "2026-05-02")

    def test_threshold(self):
        self.assertFalse(quota.over_threshold(10**9, 0, 0.9))       # unlimited quota
        self.assertFalse(quota.over_threshold(10**9, 100, 0))       # no local cutoff
        self.assertFalse(quota.over_threshold(89, 100, 0.9))
        self.assertTrue(quota.over_threshold(90, 100, 0.9))

    def test_usage_from_result(self):
        u = quota.usage_from_result({"usage": {"input_tokens": 5, "output_tokens": 7, "cache_read_input_tokens": 100}})
        self.assertEqual(u, {"input_tokens": 5, "output_tokens": 7, "cache_read_tokens": 100, "cache_write_tokens": 0})


class LogTests(IsolatedTest):
    def test_counts_input_and_output_only(self):
        quota.record({"day": "2026-05-01", "input_tokens": 10, "output_tokens": 5, "cache_read_tokens": 1000})
        quota.record({"day": "2026-05-01", "input_tokens": 1, "output_tokens": 1})
        quota.record({"day": "2026-04-30", "input_tokens": 99, "output_tokens": 99})
        with paths.usage_log().open("a", encoding="utf-8") as f:
            f.write("not json\n")
        self.assertEqual(quota.used_on("2026-05-01"), 17)
        self.assertEqual(len(quota.jobs_on("2026-05-01")), 2)


class SlotTests(IsolatedTest):
    def test_limit_and_release(self):
        a, b, c = (quota.Slot(2, f"j{i}") for i in range(3))
        self.assertTrue(a.try_acquire())
        self.assertTrue(b.try_acquire())
        self.assertFalse(c.try_acquire())
        self.assertEqual(sorted(h["job"] for h in c.holders()), ["j0", "j1"])
        a.release()
        self.assertTrue(c.try_acquire())
        b.release()
        c.release()

    def test_stale_slot_reclaimed(self):
        d = paths.state_dir() / "slots"
        d.mkdir(parents=True)
        (d / "0.lock").write_text(json.dumps({"pid": 2**22 + 12345, "job": "dead"}), encoding="utf-8")
        s = quota.Slot(1, "new")
        self.assertTrue(s.try_acquire())
        s.release()

    def test_unlimited(self):
        self.assertTrue(quota.Slot(0, "x").try_acquire())

    def test_pid_alive(self):
        self.assertTrue(quota.pid_alive(os.getpid()))
        self.assertFalse(quota.pid_alive(2**22 + 12345))


if __name__ == "__main__":
    unittest.main()
