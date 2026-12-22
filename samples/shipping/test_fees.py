import unittest

from fees import shipping_fee


class ShippingTests(unittest.TestCase):
    def test_free_shipping_at_threshold(self):
        self.assertEqual(shipping_fee(50, False), 0)

    def test_standard_delivery(self):
        self.assertEqual(shipping_fee(49, False), 5)

    def test_premium_delivery(self):
        self.assertEqual(shipping_fee(20, True), 0)
