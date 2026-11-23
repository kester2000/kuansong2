import unittest
from relay.outcome import ranks


class OutcomeTests(unittest.TestCase):
    def test_tie_and_forfeit(self):
        self.assertEqual(ranks({"a":2,"b":2},["a","b"],{}),{"a":1,"b":1})
        self.assertEqual(ranks({"a":8,"b":2},["a","b"],{"a":"timeout"}),{"a":2,"b":1})

    def test_partial_is_abnormal(self):
        with self.assertRaises(ValueError):
            ranks({"b":2},["a","b"],{})
