import os, re, json, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

# Scanner Vinted public pages. Configure VINTED_SEARCH_URLS as JSON array in GitHub Secrets.
# Uses only low-frequency public page requests; if Vinted blocks/changes markup, exits clearly.
SEARCH_URLS = json.loads(os.getenv("VINTED_SEARCH_URLS", "[]")) or load_json(Path("search_urls.json"), [])
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
MIN_DISCOUNT = float(os.getenv("MIN_DISCOUNT_PERCENT", "35"))
MIN_SAVING = float(os.getenv("MIN_SAVING_EUR", "50"))
MARKET_FILE = Path("market_prices.json")
SEEN_FILE = Path("seen_listings.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; price-watch/1.0; authorized research)"}

def telegram(text):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets are missing")
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                      data={"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": False}, timeout=20)
    r.raise_for_status()

def load_json(path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except Exception: return default

def extract_items(html):
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    # Vinted product cards commonly expose their title, price and item URL in page HTML.
    for a in soup.select('a[href*="/items/"]'):
        href = a.get("href", "")
        if not re.search(r"/items/\\d+", href): continue
        url = href if href.startswith("http") else "https://www.vinted.fr" + href
        title = a.get("title") or a.get_text(" ", strip=True)
        if not title or len(title) < 5: continue
        card = a
        for _ in range(4):
            if card.parent: card = card.parent
        text = card.get_text(" ", strip=True)
        m = re.search(r"(\\d[\\d\\s]*[,\\.]\\d{2})\\s*€", text)
        if not m: continue
        price = float(m.group(1).replace(" ", "").replace(",", "."))
        found[url] = {"title": title[:180], "price": price, "url": url}
    # Also inspect JSON-LD product records if card selectors are unavailable.
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.string or node.get_text())
            records = data if isinstance(data, list) else [data]
            for d in records:
                if d.get("@type") != "Product": continue
                title = d.get("name", "")
                url = d.get("url", "")
                offers = d.get("offers", {})
                price = float(offers.get("price", 0) or 0) if isinstance(offers, dict) else 0
                if title and url and price > 0:
                    found[url] = {"title": title[:180], "price": price, "url": url}
        except Exception: pass
    return list(found.values())

def main():
    if not SEARCH_URLS:
        raise SystemExit("Set VINTED_SEARCH_URLS in GitHub Actions secrets as a JSON array of Vinted search URLs.")
    markets = load_json(MARKET_FILE, {})
    seen = load_json(SEEN_FILE, {})
    all_items = []
    for i, url in enumerate(SEARCH_URLS):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            if r.status_code in (403, 429, 503):
                raise RuntimeError(f"Vinted returned HTTP {r.status_code}; stopping to avoid retries/blocks.")
            r.raise_for_status()
            all_items.extend(extract_items(r.text))
        except Exception as e:
            print(f"Search failed: {url} — {e}")
        if i < len(SEARCH_URLS)-1: time.sleep(8)
    alerts = 0
    for item in all_items:
        title = item["title"]
        # Market price lookup is intentionally exact-key only; don't invent a market value.
        market = markets.get(title)
        if not isinstance(market, (int, float)) or market <= 0: continue
        discount = (market-item["price"])/market*100
        saving = market-item["price"]
        key = hashlib.sha256(item["url"].encode()).hexdigest()
        if discount < MIN_DISCOUNT or saving < MIN_SAVING or key in seen: continue
        telegram(f"🎯 BON PLAN VINTED POTENTIEL\n{title}\nPrix : {item['price']:.2f} €\nPrix marché de référence : {market:.2f} €\nÉcart : {discount:.1f}% ({saving:.2f} €)\nLien : {item['url']}\nAuthenticité, état et vendeur à vérifier.")
        seen[key] = datetime.now(timezone.utc).isoformat()
        alerts += 1
    SEEN_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")
    print(f"Listings found: {len(all_items)}; alerts sent: {alerts}")

if __name__ == "__main__": main()
