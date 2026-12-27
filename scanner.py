import os, re, json, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
MIN_DISCOUNT = float(os.getenv("MIN_DISCOUNT_PERCENT", "35"))
MIN_SAVING = float(os.getenv("MIN_SAVING_EUR", "50"))
MARKET_FILE = Path("market_prices.json")
SEEN_FILE = Path("seen_listings.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def telegram(message):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets missing: TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID")
    response = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": False}, timeout=20)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")

def extract_items(html):
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.select('a[href*="/items/"]'):
        href = a.get("href", "")
        if not re.search(r"/items/\d+", href):
            continue
        url = href if href.startswith("http") else "https://www.vinted.fr" + href
        title = a.get("title") or a.get_text(" ", strip=True)
        if not title or len(title) < 5:
            continue
        parent = a
        for _ in range(5):
            if parent.parent:
                parent = parent.parent
        text = parent.get_text(" ", strip=True)
        match = re.search(r"(\d[\d\s]*[,\.]\d{2})\s*€", text)
        if match:
            price = float(match.group(1).replace(" ", "").replace(",", "."))
            found[url] = {"title": title[:180], "price": price, "url": url}
    return list(found.values())

def main():
    urls = json.loads(os.getenv("VINTED_SEARCH_URLS", "[]"))
    if not urls:
        urls = load_json(Path("search_urls.json"), [])
    if not isinstance(urls, list) or not urls:
        raise SystemExit("No search URLs: search_urls.json must contain a JSON list.")
    print(f"Starting scan of {len(urls)} configured search pages.")
    markets = load_json(MARKET_FILE, {})
    seen = load_json(SEEN_FILE, {})
    listings = []
    for index, url in enumerate(urls):
        print(f"Fetching search {index+1}/{len(urls)}: {url}")
        try:
            response = requests.get(url, headers=HEADERS, timeout=25)
            print(f"HTTP {response.status_code}")
            if response.status_code in (403, 429, 503):
                print("Access limited/blocked by Vinted; skipping this page.")
                continue
            response.raise_for_status()
            listings.extend(extract_items(response.text))
        except Exception as exc:
            print(f"Fetch/parse error: {type(exc).__name__}: {exc}")
        if index < len(urls)-1:
            time.sleep(4)
    alert_count = 0
    for item in listings:
        market = markets.get(item["title"])
        if not isinstance(market, (int, float)) or market <= 0:
            continue
        discount = (market-item["price"])/market*100
        saving = market-item["price"]
        key = hashlib.sha256(item["url"].encode()).hexdigest()
        if discount < MIN_DISCOUNT or saving < MIN_SAVING or key in seen:
            continue
        telegram(f"🎯 BON PLAN VINTED POTENTIEL\n{item['title']}\nPrix annonce : {item['price']:.2f} €\nPrix neuf de référence : {market:.2f} € (modèle détecté : {matched_model})\nDécote : {discount:.1f}% (économie {saving:.2f} €)\n{item['url']}\nVérifier vendeur, état et authenticité.")
        seen[key] = datetime.now(timezone.utc).isoformat()
        alert_count += 1
    SEEN_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")
    print(f"Finished. Listings parsed: {len(listings)}; alerts sent: {alert_count}.")
if __name__ == "__main__":
    main()
