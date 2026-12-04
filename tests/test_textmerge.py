import unittest

from dictate.textmerge import merge


class TestMerge(unittest.TestCase):
    def test_no_overlap_appends_all(self):
        self.assertEqual(merge("hello world", "goodbye now"), "goodbye now")

    def test_full_containment_appends_nothing(self):
        self.assertEqual(merge("hello world", "hello world"), "")

    def test_partial_word_overlap(self):
        self.assertEqual(merge("hello world this is", "this is a test"), "a test")

    def test_empty_raw(self):
        self.assertEqual(merge("hello", ""), "")
        self.assertEqual(merge("", ""), "")

    def test_empty_committed(self):
        self.assertEqual(merge("", "hello world"), "hello world")

    def test_longest_overlap_wins(self):
        # committed ends with "a b c"; raw starts with "b c d e" -> k=2, not k=1
        self.assertEqual(merge("x a b c", "b c d e"), "d e")

    def test_single_word_overlap(self):
        self.assertEqual(merge("end start", "start here"), "here")


if __name__ == "__main__":
    unittest.main()
