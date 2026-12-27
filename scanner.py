import os, re, json, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
import requests
from bs4 import BeautifulSoup

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
# Comparaison avec les annonces Vinted comparables visibles, pas avec le prix neuf.
MIN_DISCOUNT = float(os.getenv("MIN_DISCOUNT_PERCENT", "40"))
MIN_SAVING = float(os.getenv("MIN_SAVING_EUR", "100"))
MIN_COMPS = int(os.getenv("MIN_COMPARABLE_LISTINGS", "4"))
SEEN_FILE = Path("seen_listings.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
STOPWORDS = {"occasion", "excellent", "etat", "état", "neuf", "comme", "boite", "boîte", "avec", "sans", "pour", "vend", "vente", "lot", "accessoire", "accessoires", "fonctionne", "marche", "marche", "original", "authentique", "protection", "coque", "chargeur", "cable", "câble"}

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def telegram(message):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets missing: TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID")
    for attempt in range(1, 4):
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": False},
                timeout=(10, 30),
            )
            response.raise_for_status()
            if response.json().get("ok"):
                return True
            raise RuntimeError("Telegram API returned ok=false")
        except (requests.RequestException, RuntimeError) as exc:
            print(f"Telegram send attempt {attempt}/3 failed: {type(exc).__name__}: {exc}")
            if attempt < 3:
                time.sleep(2 ** attempt)
    return False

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

def product_key(title):
    # Clé approximative du modèle : retire les mots d'état/vente et garde les termes de produit.
    normalized = title.casefold()
    normalized = re.sub(r"[^a-z0-9à-ÿ]+", " ", normalized)
    tokens = [t for t in normalized.split() if t not in STOPWORDS and len(t) > 1]
    # Les mots de modèle (ex. iPhone 15, DJI Mini 4 Pro, Dyson V15) sont conservés.
    return " ".join(tokens[:7])

def main():
    urls = load_json(Path("search_urls.json"), [])
    if not isinstance(urls, list) or not urls:
        raise SystemExit("search_urls.json must contain a JSON list.")
    print(f"Scanning {len(urls)} Vinted search pages for comparable listings.")
    seen = load_json(SEEN_FILE, {})
    listings = []
    for index, url in enumerate(urls):
        print(f"Fetching search {index+1}/{len(urls)}: {url}")
        try:
            response = requests.get(url, headers=HEADERS, timeout=25)
            print(f"HTTP {response.status_code}")
            if response.status_code in (403, 429, 503):
                print("Vinted rate limit/access restriction; skipping page.")
                continue
            response.raise_for_status()
            listings.extend(extract_items(response.text))
        except Exception as exc:
            print(f"Fetch/parse error: {type(exc).__name__}: {exc}")
        if index < len(urls)-1:
            time.sleep(4)

    # Médiane des prix affichés pour des titres proches. Écarte les groupes trop petits
    # pour éviter de présenter une estimation fragile comme un prix de marché.
    groups = defaultdict(list)
    for item in listings:
        key = product_key(item["title"])
        if key and len(key.split()) >= 2:
            groups[key].append(item)

    alert_count = 0
    skipped_no_comps = 0
    skipped_low_margin = 0
    for item in listings:
        key_id = hashlib.sha256(item["url"].encode()).hexdigest()
        if key_id in seen:
            continue
        key = product_key(item["title"])
        peers = [p["price"] for p in groups.get(key, []) if p["url"] != item["url"]]
        if len(peers) < MIN_COMPS:
            skipped_no_comps += 1
            continue
        # Médiane robuste aux annonces anormalement chères ou bon marché.
        peers.sort()
        n = len(peers)
        market = (peers[n//2] if n % 2 else (peers[n//2-1] + peers[n//2]) / 2)
        discount = (market-item["price"])/market*100 if market > 0 else 0
        saving = market-item["price"]
        if discount < MIN_DISCOUNT or saving < MIN_SAVING:
            skipped_low_margin += 1
            continue
        message = (
            f"💎 BON PLAN À VÉRIFIER — {discount:.0f}% sous les annonces comparables\n"
            f"{item['title']}\nPrix Vinted : {item['price']:.2f} €\n"
            f"Prix de marché estimé Vinted : {market:.2f} € (médiane de {len(peers)} annonces comparables)\n"
            f"Écart brut estimé : {saving:.2f} €\n{item['url']}\n"
            "Estimation basée sur les prix affichés d'annonces actives, pas sur les ventes conclues. "
            "Vérifier que le modèle, l'état et les accessoires sont comparables."
        )
        if telegram(message):
            seen[key_id] = datetime.now(timezone.utc).isoformat()
            alert_count += 1
        else:
            print(f"Telegram failed; will retry next scan: {item['url']}")
        time.sleep(1)

    SEEN_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")
    print(f"Finished. Parsed: {len(listings)}; alerts: {alert_count}; too few comparables: {skipped_no_comps}; below thresholds: {skipped_low_margin}.")
if __name__ == "__main__":
    main()
