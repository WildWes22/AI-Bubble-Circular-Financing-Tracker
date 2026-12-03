#!/usr/bin/env python3
"""Tests for tools/fetch_press.py that need no network. Run: python3 tools/tests/test_fetch_press.py"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import fetch_press as fp  # noqa: E402


class TestClassify(unittest.TestCase):
    def test_statuses(self):
        for code in (401, 403, 429, 500, 404):
            self.assertEqual(fp.classify(code, b"x"), f"HTTP {code}")
        self.assertEqual(fp.classify(0, b""), "no response")

    def test_challenge_paywall_empty_and_good(self):
        self.assertEqual(fp.classify(200, b"<title>Just a moment...</title><p>Enable JavaScript and cookies to continue</p>"), "challenge page")
        self.assertEqual(fp.classify(200, b"<html><body><h1>Access Denied</h1></body></html>"), "challenge page")
        long_pay = ("<p>" + "news " * 400 + "</p><p>Subscribe to continue reading</p>").encode()
        self.assertEqual(fp.classify(200, long_pay), "paywall")
        self.assertTrue(fp.classify(200, b"<p>short</p>").startswith("near-empty page"))
        good = ("<html><script>var x=1;</script><p>" + "word " * 400 + "</p></html>").encode()
        self.assertIsNone(fp.classify(200, good))

    def test_front_page(self):
        self.assertTrue(fp.is_front_page("https://www.investing.com/"))
        self.assertTrue(fp.is_front_page("https://www.datacenterdynamics.com"))
        self.assertFalse(fp.is_front_page("https://www.anthropic.com/news/x"))
        self.assertFalse(fp.is_front_page("https://site.com/?p=12"))


class TestWayback(unittest.TestCase):
    def test_lookup_builds_id_address(self):
        calls = []
        def fake_get(url):
            calls.append(url)
            return 200, json.dumps({"archived_snapshots": {"closest": {"available": True, "timestamp": "20261116120000",
                                    "url": "http://web.archive.org/web/20261116120000/https://www.afr.com/a"}}}).encode(), url
        ts, addr = fp.wayback_lookup("https://www.afr.com/a", fake_get)
        self.assertEqual(ts, "20261116120000")
        self.assertEqual(addr, "https://web.archive.org/web/20261116120000id_/https://www.afr.com/a")
        self.assertTrue(calls[0].startswith("https://archive.org/wayback/available?url="))

    def test_lookup_none_when_unavailable(self):
        self.assertEqual(fp.wayback_lookup("https://x/y", lambda u: (200, b'{"archived_snapshots": {}}', u)), (None, None))
        self.assertEqual(fp.wayback_lookup("https://x/y", lambda u: (503, b"", u)), (None, None))


class TestQueueFile(unittest.TestCase):
    def test_queue_columns_and_rows(self):
        rows = fp.read_queue()
        self.assertGreaterEqual(len(rows), 7)
        self.assertEqual(list(rows[0].keys()), fp.QUEUE_COLUMNS)
        for r in rows:
            with self.subTest(q=r["queue_id"]):
                self.assertTrue(r["url"].startswith("https://"))
                self.assertIn(r["status"], {"pending", "needs_url"} | {s for s in [r["status"]] if s.startswith(("fetched", "failed"))})
                self.assertTrue(r["for_candidates"])

    def test_ext_for(self):
        self.assertEqual(fp.ext_for("https://a/b.pdf", b""), ".pdf")
        self.assertEqual(fp.ext_for("https://a/b", b"%PDF-1.4"), ".pdf")
        self.assertEqual(fp.ext_for("https://a/b", b"<html>"), ".html")


if __name__ == "__main__":
    unittest.main(verbosity=2)
