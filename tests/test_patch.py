import unittest

from src import patch as patchlib

BEFORE = "alpha\nbeta\ngamma\ndelta\nepsilon\nzeta\neta\ntheta\n"


class TestRoundTrip(unittest.TestCase):
    def test_generated_patch_reproduces_the_work_tree_exactly(self):
        """The workspace adapter's core guarantee. If this fails, nothing else means anything."""
        base = {"f.txt": BEFORE}
        work = {"f.txt": BEFORE.replace("delta\n", "delta prime\n")}
        result = patchlib.apply_strict(patchlib.clean(patchlib.generate(base, work)), base)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.tree, work)

    def test_multi_file_round_trip(self):
        base = {"a.txt": BEFORE, "b.txt": BEFORE}
        work = {"a.txt": BEFORE.replace("beta", "BETA"), "b.txt": BEFORE.replace("eta\n", "ETA\n")}
        result = patchlib.apply_strict(patchlib.generate(base, work), base)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.tree, work)


class TestStrictApply(unittest.TestCase):
    def setUp(self):
        self.base = {"f.txt": BEFORE}
        self.work = {"f.txt": BEFORE.replace("delta\n", "delta prime\n")}
        self.good = patchlib.generate(self.base, self.work)

    def test_rejects_a_hunk_header_that_points_at_the_wrong_line(self):
        drifted = self.good.replace("@@ -1,7 +1,7 @@", "@@ -8,7 +8,7 @@")
        result = patchlib.apply_strict(drifted, self.base)
        self.assertFalse(result.ok)
        self.assertEqual(result.tree, self.base, "a rejected patch must leave the tree alone")

    def test_rejects_an_unknown_path(self):
        elsewhere = self.good.replace("b/f.txt", "b/repo/f.txt")
        result = patchlib.apply_strict(elsewhere, self.base)
        self.assertFalse(result.ok)
        self.assertIn("unknown path", result.reason)

    def test_rejects_malformed_text(self):
        result = patchlib.apply_strict("this is not a patch", self.base)
        self.assertFalse(result.ok)
        self.assertIn("malformed", result.reason)


class TestLenientApply(unittest.TestCase):
    def setUp(self):
        self.base = {"f.txt": BEFORE}
        self.work = {"f.txt": BEFORE.replace("delta\n", "delta prime\n")}
        self.good = patchlib.generate(self.base, self.work)

    def test_recovers_a_drifted_hunk_header(self):
        drifted = self.good.replace("@@ -1,7 +1,7 @@", "@@ -8,7 +8,7 @@")
        result = patchlib.apply_lenient(drifted, self.base)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.tree, self.work)

    def test_reports_partial_when_one_hunk_of_two_fails(self):
        """The hazard the lenient applier introduces and the strict one cannot."""
        long_base = {"f.txt": "".join("line %d\n" % n for n in range(1, 41))}
        long_work = {
            "f.txt": long_base["f.txt"]
            .replace("line 3\n", "line 3 edited\n")
            .replace("line 38\n", "line 38 edited\n")
        }
        patch_text = patchlib.generate(long_base, long_work)
        self.assertEqual(patchlib.hunk_count(patch_text), 2)
        broken = patch_text.replace(" line 2\n", " line 2 as it used to be\n", 1)
        result = patchlib.apply_lenient(broken, long_base)
        self.assertFalse(result.ok)
        self.assertTrue(result.partial)
        self.assertNotEqual(result.tree, long_base)
        self.assertNotEqual(result.tree, long_work)


class TestParse(unittest.TestCase):
    def test_hunk_body_is_bounded_by_the_declared_counts(self):
        """Prose and fences after the diff must not be read as context lines."""
        base = {"f.txt": BEFORE}
        work = {"f.txt": BEFORE.replace("delta\n", "delta prime\n")}
        wrapped = "Here you go:\n\n```diff\n" + patchlib.generate(base, work) + "```\n\nDone.\n"
        parsed = patchlib.parse(wrapped)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(len(parsed[0].hunks), 1)
        self.assertTrue(patchlib.apply_strict(wrapped, base).ok)

    def test_crlf_patch_text_applies_to_an_lf_tree(self):
        base = {"f.txt": BEFORE}
        work = {"f.txt": BEFORE.replace("delta\n", "delta prime\n")}
        crlf = patchlib.generate(base, work).replace("\n", "\r\n")
        result = patchlib.apply_strict(crlf, base)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.tree, work)


if __name__ == "__main__":
    unittest.main()
