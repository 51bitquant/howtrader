"""
Tests for mention_spike_signal.py. All HTTP calls are mocked, no API key is needed.

run from the examples folder:  python -m unittest test_mention_spike_signal -v
"""

import json
import unittest
from datetime import date, timedelta
from unittest import mock

import mention_spike_signal as spike

TODAY = date(2026, 3, 10)


def series(values, lag=2):
    """daily points ending `lag` days before today, counts arrive late."""
    last = TODAY - timedelta(days=lag)
    start = last - timedelta(days=len(values) - 1)
    return [{"date": str(start + timedelta(days=i)), "value": v} for i, v in enumerate(values)]


def response(payload, status=200):
    fake = mock.Mock(status_code=status)
    fake.json.return_value = payload
    return fake


class FindSpikeTest(unittest.TestCase):

    def test_spike_on_the_last_day_that_arrived(self):
        found = spike.find_spike(series([10] * 6 + [40]), TODAY, 3.0, 20)
        self.assertEqual(found, {"date": "2026-03-08", "mentions": 40, "average": 10.0})

    def test_newer_day_is_used_when_it_arrived(self):
        found = spike.find_spike(series([10] * 6 + [40], lag=1), TODAY, 3.0, 20)
        self.assertEqual(found["date"], "2026-03-09")

    def test_quiet_day(self):
        self.assertIsNone(spike.find_spike(series([10] * 6 + [25]), TODAY, 3.0, 20))

    def test_unfinished_today_is_ignored(self):
        points = series([10] * 7) + [{"date": str(TODAY), "value": 500}]
        self.assertIsNone(spike.find_spike(points, TODAY, 3.0, 20))

    def test_small_numbers_are_ignored(self):
        self.assertIsNone(spike.find_spike(series([1] * 6 + [9]), TODAY, 3.0, 20))

    def test_days_without_value_have_not_arrived(self):
        found = spike.find_spike(series([10] * 6 + [40, None, None], lag=0), TODAY, 3.0, 20)
        self.assertEqual(found["date"], "2026-03-08")

    def test_fewer_than_seven_days_is_not_enough(self):
        self.assertIsNone(spike.find_spike(series([10] * 5 + [40]), TODAY, 3.0, 20))
        self.assertIsNone(spike.find_spike(series([10] * 5 + [None, 40]), TODAY, 3.0, 20))


class RunTest(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.dict("os.environ", {"ASSETFEED_API_KEY": "test-key",
                                                 "HOWTRADER_PASSPHRASE": "secret"}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_script(self, values, webhook_reply=None, api_reply=None):
        api_reply = api_reply or response({"success": True, "data": {"series": series(values)}})
        webhook_reply = webhook_reply or response({"status": "success", "msg": ""})
        with mock.patch.object(spike.requests, "get", return_value=api_reply) as get, \
                mock.patch.object(spike.requests, "post", return_value=webhook_reply) as post:
            code = spike.run(["bitcoin", "--tv-id", "btc_mentions"], today=TODAY)
        return code, get, post

    def test_spike_is_sent_to_webhook(self):
        code, get, post = self.run_script([10] * 6 + [40])

        self.assertEqual(code, 0)
        self.assertEqual(get.call_args.args[0], "https://api.assetfeed.com/api/v2/get_chart_data")
        self.assertEqual(get.call_args.kwargs["params"],
                         {"class": "crypto", "identifier": "bitcoin", "kind": "mentions", "days": 7})
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer test-key"})

        self.assertEqual(post.call_args.args[0], "http://127.0.0.1:9999/webhook")
        self.assertEqual(json.loads(post.call_args.kwargs["data"]), {
            "passphrase": "secret",
            "tv_id": "btc_mentions",
            "action": "mention_spike",
            "asset": "bitcoin",
            "date": "2026-03-08",
            "mentions": 40,
            "average": 10.0,
        })

    def test_nothing_is_sent_without_spike(self):
        code, _, post = self.run_script([10] * 7)
        self.assertEqual(code, 0)
        post.assert_not_called()

    def test_api_error(self):
        error = response({"success": False, "error": {"code": "too_many_requests",
                                                      "message": "too many requests"}}, status=429)
        code, _, post = self.run_script([], api_reply=error)
        self.assertEqual(code, 1)
        post.assert_not_called()

    def test_webhook_refuses_passphrase(self):
        refused = response({"status": "failure", "msg": "passphrase is incorrect"})
        code, _, _ = self.run_script([10] * 6 + [40], webhook_reply=refused)
        self.assertEqual(code, 1)

    def test_missing_key(self):
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(spike.requests, "get") as get:
            self.assertEqual(spike.run(["bitcoin", "--tv-id", "x"], today=TODAY), 1)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
