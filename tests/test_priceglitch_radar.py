import unittest
from priceglitch_radar import parse_price, extract_price, is_physical_product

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
    def test_generic_group_order_rejected(self):\n        self.assertFalse(is_physical_product('Commande groupée de bons cadeaux', 'bon de commande collectif', 'https://example.com'))\n    def test_service_rejected(self):\n        self.assertFalse(is_physical_product('Abonnement assurance', 'service premium', 'https://example.com'))\n    def test_named_product_accepted(self):\n        self.assertTrue(is_physical_product('Dyson V15 aspirateur 299 €', 'erreur de prix', 'https://example.com/product'))\n    def test_non_euro_ignored(self):
        html = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"129.99","priceCurrency":"USD"}}</script>'
        self.assertIsNone(extract_price(html))

if __name__ == "__main__":
    unittest.main()
