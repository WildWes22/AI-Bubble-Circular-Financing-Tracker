#!/usr/bin/env python3
"""Tests for tools/check_description.py. Run: python3 tools/tests/test_check_description.py"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import check_description as cd  # noqa: E402


class TestReaders(unittest.TestCase):
    def test_read_const_literal_sets_and_dicts(self):
        src = 'X = 1\nFORMS = {"8-K", "10-Q"}\nM = {"a": "core", "b": "other"}\nE = {("t", "c"): {"p", "q"}}\n'
        self.assertEqual(cd.read_const(src, "FORMS"), {"8-K", "10-Q"})
        self.assertEqual(cd.elements(cd.read_const(src, "FORMS")), ["10-Q", "8-K"])
        self.assertEqual(cd.elements(cd.read_const(src, "M")), ["a", "b"])           # dict: keys
        self.assertEqual(cd.elements(cd.read_const(src, "E")), ["p", "q"])           # dict of sets: values
        self.assertIsNone(cd.read_const(src, "MISSING"))

    def test_read_const_ignores_non_literals(self):
        self.assertIsNone(cd.read_const("R = re.compile('x')\n", "R"))

    def test_read_crons(self):
        y = "on:\n  schedule:\n    - cron: '30 21 * * 1-5'\n    - cron: '15 3 * * 2-6'\n  workflow_dispatch:\n"
        self.assertEqual(cd.read_crons(y), ["30 21 * * 1-5", "15 3 * * 2-6"])

    def test_every_registered_set_reads_on_head(self):
        for path, name, kind in cd.REGISTRY:
            with self.subTest(path=path, name=name):
                val = cd.read_set(cd.file_now(path), name, kind)
                self.assertIsNotNone(val, f"{name} not found as a literal in {path}")
                self.assertGreater(len(cd.elements(val)), 0)


class TestWholeElementMatching(unittest.TestCase):
    def test_substring_of_a_longer_element_does_not_count(self):
        toks = cd.tokens("Forms now: `S-1MEF`, `13F-HR/A`, `10-K/A`, `8-K/A`.")
        for short in ("S-1", "13F-HR", "10-K", "8-K", "13", "K"):
            with self.subTest(short=short):
                self.assertFalse(cd.stated(short, toks))
        for whole in ("S-1MEF", "13F-HR/A", "10-K/A", "8-K/A"):
            self.assertTrue(cd.stated(whole, toks))

    def test_multiword_elements_need_whole_words(self):
        toks = cd.tokens("Added SCHEDULE 13D, SCHEDULE 13G/A and DEF 14A (plus FWP).")
        self.assertTrue(cd.stated("SCHEDULE 13D", toks))
        self.assertTrue(cd.stated("SCHEDULE 13G/A", toks))
        self.assertTrue(cd.stated("DEF 14A", toks))
        self.assertTrue(cd.stated("FWP", toks))
        self.assertFalse(cd.stated("SCHEDULE 13G", toks))     # only 13G/A was named

    def test_whitespace_inside_an_element_is_normalised(self):
        toks = cd.tokens("Crons: `30  21 * * 1-5` and \"15 3  *  * 2-6\".")
        self.assertTrue(cd.stated("30 21 * * 1-5", toks))
        self.assertTrue(cd.stated("15 3 * * 2-6", toks))
        self.assertFalse(cd.stated("10 12 * * 1-5", toks))

    def test_quotes_around_items_are_ignored(self):
        toks = cd.tokens("‘FWP’, \"CERT\", '25-NSE'")
        for e in ("FWP", "CERT", "25-NSE"):
            self.assertTrue(cd.stated(e, toks))


class TestAgainstTempGitRepo(unittest.TestCase):
    """Self-contained git repository tests verifying base-vs-working-tree set diffs."""

    BASE_COLLECT_YML = (
        "name: collect\non:\n  schedule:\n"
        "    - cron: '10 12 * * 1-5'\n"
        "    - cron: '30 21 * * 1-5'\n"
        "    - cron: '15 3 * * 2-6'\n"
    )
    NEW_COLLECT_YML = (
        "name: collect\non:\n  schedule:\n"
        "    - cron: '30 21 * * 1-5'\n"
        "    - cron: '15 3 * * 2-6'\n"
    )
    BASE_COLLECT_PY = 'FORMS = {"8-K", "10-Q", "S-1", "13F-HR", "SC 13D"}\n'
    NEW_COLLECT_PY = (
        'FORMS = {"8-K", "10-Q", "S-1", "S-1MEF", "13F-HR", "13F-HR/A", '
        '"SC 13D", "SCHEDULE 13D", "FWP", "424B2"}\n'
    )

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, ".github", "workflows"))
        os.makedirs(os.path.join(self.tmp, "tools"))
        with open(os.path.join(self.tmp, ".github", "workflows", "collect.yml"), "w", encoding="utf-8") as f:
            f.write(self.BASE_COLLECT_YML)
        with open(os.path.join(self.tmp, "tools", "collect.py"), "w", encoding="utf-8") as f:
            f.write(self.BASE_COLLECT_PY)
        env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
               "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, env=env, check=True)
        subprocess.run(["git", "add", "."], cwd=self.tmp, env=env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=self.tmp, env=env, check=True)
        self.saved_root = cd.ROOT
        cd.ROOT = self.tmp

    def tearDown(self):
        cd.ROOT = self.saved_root
        shutil.rmtree(self.tmp)

    def _edit_crons(self):
        with open(os.path.join(self.tmp, ".github", "workflows", "collect.yml"), "w", encoding="utf-8") as f:
            f.write(self.NEW_COLLECT_YML)

    def _edit_forms(self):
        with open(os.path.join(self.tmp, "tools", "collect.py"), "w", encoding="utf-8") as f:
            f.write(self.NEW_COLLECT_PY)

    def test_unchanged_sets_require_nothing(self):
        self.assertEqual(cd.check("HEAD", ""), [])

    def test_cron_change_without_listing_fails(self):
        self._edit_crons()
        problems = cd.check("HEAD", "no crons named here")
        self.assertEqual(problems, [(".github/workflows/collect.yml", "collect.yml crons", ["15 3 * * 2-6", "30 21 * * 1-5"])])

    def test_cron_change_with_full_listing_passes(self):
        self._edit_crons()
        body = "The whole schedule: `30 21 * * 1-5` (afternoon) and `15 3 * * 2-6` (evening)."
        self.assertEqual(cd.check("HEAD", body), [])

    def test_partial_listing_names_what_is_missing(self):
        self._edit_crons()
        body = "Removed `10 12 * * 1-5`; kept `30 21 * * 1-5`."
        problems = {n: m for _, n, m in cd.check("HEAD", body)}
        self.assertEqual(problems.get("collect.yml crons"), ["15 3 * * 2-6"])

    def test_form_set_change_requires_whole_resulting_set(self):
        self._edit_forms()
        # Naming only newly added forms (including S-1MEF and 13F-HR/A) must still report S-1, 13F-HR, 8-K, 10-Q, SC 13D missing.
        body = "Added: `S-1MEF`, `13F-HR/A`, `SCHEDULE 13D`, `FWP`, `424B2`."
        problems = {n: m for _, n, m in cd.check("HEAD", body)}
        self.assertIn("FORMS", problems)
        self.assertEqual(sorted(problems["FORMS"]), ["10-Q", "13F-HR", "8-K", "S-1", "SC 13D"])
        # Naming every element of the resulting set passes.
        full_body = "Forms: `8-K`, `10-Q`, `S-1`, `S-1MEF`, `13F-HR`, `13F-HR/A`, `SC 13D`, `SCHEDULE 13D`, `FWP`, `424B2`."
        self.assertEqual(cd.check("HEAD", full_body), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
