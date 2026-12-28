import unittest

from lego_technic_radar import find_set, price_from, vinted_search_urls


class RadarParsingTests(unittest.TestCase):
    def test_price_french_decimal(self):
        self.assertEqual(price_from("Prix : 49,90 €"), 49.90)

    def test_price_currency_before_amount(self):
        self.assertEqual(price_from("Prix € 1 099,99"), 1099.99)

    def test_price_eur_and_thousands_separator(self):
        self.assertEqual(price_from("1.299,00 EUR"), 1299.00)

    def test_price_without_currency_is_ignored(self):
        self.assertIsNone(price_from("3 696 pièces"))

    def test_exact_set_reference(self):
        self.assertEqual(find_set("LEGO Technic 42115 Lamborghini"), "42115")

    def test_model_alias_with_accent_normalization(self):
        self.assertEqual(find_set("Lego Technic Lamborghini Sian FKP 37"), "42115")

    def test_model_alias_without_set_number(self):
        self.assertEqual(find_set("LEGO Technic Bugatti Chiron"), "42083")

    def test_generic_technic_is_not_a_premium_set_match(self):
        self.assertIsNone(find_set("LEGO Technic voiture de course"))

    def test_all_reference_searches_are_rotatable_and_newest_first(self):
        searches = vinted_search_urls()
        self.assertEqual(len(searches), 9)
        self.assertTrue(all("order=newest_first" in url for _, url in searches))


if __name__ == "__main__":
    unittest.main()
