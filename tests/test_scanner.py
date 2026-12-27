import unittest
from datetime import datetime, timezone

import scanner


class ScannerTests(unittest.TestCase):
    def test_exact_model_queries(self):
        self.assertEqual(
            scanner.sold_search_keyword("Apple iPhone 15 Pro Max 256 Go en très bon état"),
            "Apple iPhone 15 Pro Max 256GB",
        )
        self.assertEqual(
            scanner.sold_search_keyword("DJI Mini 4 Pro Fly More Combo"),
            "DJI Mini 4 Pro",
        )
        self.assertEqual(
            scanner.sold_search_keyword("Dyson V15 Detect Absolute"),
            "Dyson V15",
        )

    def test_generic_titles_are_ignored(self):
        self.assertIsNone(scanner.sold_search_keyword("Apple en bon état"))
        self.assertIsNone(scanner.sold_search_keyword("MacBook Air"))
        self.assertIsNone(scanner.sold_search_keyword("Nintendo Switch"))
        self.assertIsNone(scanner.sold_search_keyword("AirPods Pro"))

    def test_completed_used_sales_only(self):
        today = datetime.now(timezone.utc).date().isoformat()
        items = []
        prices = [600, 620, 640, 660, 680]
        for index, price in enumerate(prices):
            items.append({
                "title": f"Apple iPhone 15 Pro Max 256GB occasion {index}",
                "url": f"https://www.ebay.fr/itm/{1000 + index}",
                "listingType": "sold",
                "soldPrice": str(price),
                "soldCurrency": "EUR",
                "endedAt": today,
                "sellerType": "private",
                "condition": "Occasion",
                "conditionId": 3000,
                "bestOfferAccepted": False,
            })

        # A business seller must not enter the private-seller benchmark.
        business = dict(items[0])
        business["sellerType"] = "business"
        business["soldPrice"] = "20"
        items.append(business)

        result = scanner.clean_sold_comps({"items": items}, "Apple iPhone 15 Pro Max 256GB")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["sample_count"], 5)
        self.assertEqual(result["median"], 640)

    def test_different_iphone_variant_is_not_a_comparable(self):
        today = datetime.now(timezone.utc).date().isoformat()
        items = []
        for index in range(5):
            items.append({
                "title": f"Apple iPhone 15 Plus 256 GB occasion {index}",
                "url": f"https://www.ebay.fr/itm/{3000 + index}",
                "listingType": "sold",
                "soldPrice": "500",
                "soldCurrency": "EUR",
                "endedAt": today,
                "sellerType": "private",
                "condition": "Occasion",
                "conditionId": 3000,
                "bestOfferAccepted": False,
            })
        result = scanner.clean_sold_comps({"items": items}, "Apple iPhone 15 Pro Max 256GB")
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual(result["sample_count"], 0)

    def test_accessories_and_broken_items_are_excluded(self):
        self.assertTrue(scanner.is_accessory_or_broken("Coque iPhone 15 Pro Max"))
        self.assertTrue(scanner.is_accessory_or_broken("Chargeur Dyson V15"))
        self.assertTrue(scanner.is_accessory_or_broken("DJI Mini 4 Pro pour pièces"))
        self.assertFalse(scanner.is_accessory_or_broken("DJI Mini 4 Pro Fly More Combo"))
        self.assertFalse(scanner.is_accessory_or_broken("Dyson V15 Detect Absolute"))

    def test_best_offer_uses_actual_accepted_price(self):
        today = datetime.now(timezone.utc).date().isoformat()
        items = []
        for index in range(5):
            row = {
                "title": f"Apple iPhone 15 Pro Max 256GB occasion {index}",
                "url": f"https://www.ebay.fr/itm/{2000 + index}",
                "listingType": "sold",
                "soldPrice": "900",
                "soldCurrency": "EUR",
                "endedAt": today,
                "sellerType": "private",
                "condition": "Occasion",
                "conditionId": 3000,
                "bestOfferAccepted": True,
                "acceptedOfferPrice": "650",
                "acceptedOfferPriceCurrency": "EUR",
                "acceptedOfferPriceStatus": "found",
            }
            items.append(row)
        result = scanner.clean_sold_comps({"items": items}, "Apple iPhone 15 Pro Max 256GB")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["median"], 650)


if __name__ == "__main__":
    unittest.main()
