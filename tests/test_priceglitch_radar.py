import unittest
from priceglitch_radar import parse_price, extract_price, is_physical_product, extract_prices, clean_search_result_url, entry_datetime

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
    def test_generic_group_order_rejected(self):
        self.assertFalse(is_physical_product("Commande groupée de bons cadeaux", "bon de commande collectif", "https://example.com"))

    def test_service_rejected(self):
        self.assertFalse(is_physical_product("Abonnement assurance", "service premium", "https://example.com"))

    def test_named_product_accepted(self):
        self.assertTrue(is_physical_product("Dyson V15 aspirateur 299 €", "erreur de prix", "https://example.com/product"))


    def test_extract_prices_from_feed_text(self):
        self.assertEqual(extract_prices("Dyson V15 à 299 € au lieu de 499,99 €"), ["299 €", "499,99 €"])

    def test_feed_product_has_concrete_price(self):
        self.assertTrue(is_physical_product("Dyson V15 299 €", "erreur de prix", "https://example.com/product"))

    def test_bing_news_tracking_url_unwrapped(self):
        link = "https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fshop.example%2Fproduct&ref=abc"
        self.assertEqual(clean_search_result_url(link), "https://shop.example/product")

    def test_normal_url_preserved(self):
        link = "https://shop.example/product"
        self.assertEqual(clean_search_result_url(link), link)

    def test_rss_recent_date_parsed(self):
        import xml.etree.ElementTree as ET
        from datetime import timezone
        entry = ET.fromstring("<item><pubDate>Sun, 28 Dec 2026 10:00:00 GMT</pubDate></item>")
        self.assertIsNotNone(entry_datetime(entry))
        self.assertEqual(entry_datetime(entry).tzinfo, timezone.utc)

    def test_rss_missing_date_rejected(self):
        import xml.etree.ElementTree as ET
        entry = ET.fromstring("<item><title>Product</title></item>")
        self.assertIsNone(entry_datetime(entry))

    def test_non_euro_ignored(self):
        html = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"129.99","priceCurrency":"USD"}}</script>'
        self.assertIsNone(extract_price(html))

if __name__ == "__main__":
    unittest.main()
