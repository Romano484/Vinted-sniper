import unittest
from priceglitch_radar import parse_price, extract_price

class PriceParsingTests(unittest.TestCase):
    def test_euro_price(self):
        self.assertEqual(parse_price("499,99 €"), 499.99)
    def test_thousands(self):
        self.assertEqual(parse_price("1 299,00"), 1299.00)
    def test_invalid(self):
        self.assertIsNone(parse_price("prix indisponible"))
    def test_jsonld_offer(self):
        html = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"129.99","priceCurrency":"EUR"}}</script>'
        self.assertEqual(extract_price(html), 129.99)
    def test_non_euro_ignored(self):
        html = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"129.99","priceCurrency":"USD"}}</script>'
        self.assertIsNone(extract_price(html))

if __name__ == "__main__":
    unittest.main()
