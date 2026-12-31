import unittest
from decimal import Decimal
from reprice import experiment, read


class Repricing(unittest.TestCase):
    def test_reversal(self):
        a, b, cold = experiment(read())
        self.assertEqual(round(a - b, 2), Decimal('1.00'))
        self.assertEqual(round(a - cold, 2), Decimal('-3.52'))
        self.assertEqual(round(a - b - 5, 2), Decimal('-4.00'))
        self.assertTrue(0 < (cold - a) / (cold - b) < 1)

    def test_refuse_partial_duplicate_failed_or_double_counted(self):
        rows = read()
        for batch in (rows[1:], rows + rows[:1], [dict(rows[0], passed='0')] + rows[1:],
                      [dict(rows[0], generated='0')] + rows[1:]):
            with self.assertRaises(ValueError):
                experiment(batch)
