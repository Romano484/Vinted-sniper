import os
import re
import json
import time
import hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from statistics import median

import requests
from bs4 import BeautifulSoup

# Vinted scan settings
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().replace("%0A", "").replace("%0D", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
SOLD_API_KEY = os.getenv("COMPSNIPER_API_KEY", "").strip()

MIN_DISCOUNT = float(os.getenv("MIN_DISCOUNT_PERCENT", "40"))
MIN_GAP_EUR = float(os.getenv("MIN_SAVING_EUR", "100"))
MIN_SOLD_COMPS = int(os.getenv("MIN_SOLD_COMPS", "5"))
SOLD_LOOKBACK_DAYS = int(os.getenv("SOLD_LOOKBACK_DAYS", "90"))
SOLD_CACHE_DAYS = int(os.getenv("SOLD_CACHE_DAYS", "14"))
SOLD_LOOKUPS_PER_RUN = int(os.getenv("SOLD_LOOKUPS_PER_RUN", "1"))
SOLD_DAILY_BUDGET = int(os.getenv("SOLD_DAILY_BUDGET", "3"))
SOLD_MONTHLY_BUDGET = int(os.getenv("SOLD_MONTHLY_BUDGET", "80"))

URLS_FILE = Path("search_urls.json")
SEEN_FILE = Path("seen_listings.json")
EVALUATED_FILE = Path("evaluated_listings.json")
SOLD_CACHE_FILE = Path("sold_cache.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
}
SOLD_HEADERS = {
    "User-Agent": "VintedSniper/2.0 (sold-price-comparison)",
    "Accept": "application/json",
}
ACCESSORY_OR_BROKEN = re.compile(
    r"\b(coque|case|etui|étui|housse|cover|protection ecran|protection écran|"
    r"verre trempe|verre trempé|screen protector|chargeur|charger|adaptateur|"
    r"cable|câble|dock|station de charge|support|bracelet|strap|accessoire|accessory|"
    r"spare part|replacement part|piece detachee|pieces detachees|pour pi[eè]ces|"
    r"for parts|not working|ne fonctionne pas|non fonctionnel|broken|hs|"
    r"a reparer|à réparer)\b",
    re.IGNORECASE,
)

def is_accessory_or_broken(title):
    return bool(ACCESSORY_OR_BROKEN.search(str(title or "")))

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def item_id(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()

def compact_storage(title):
    match = re.search(r"\b(64|128|256|512|1024|1)\s*(go|gb|tb)\b", title, re.IGNORECASE)
    if not match:
        return ""
    amount = match.group(1)
    unit = match.group(2).upper()
    if unit == "GO":
        unit = "GB"
    return f"{amount}{unit}"

def sold_search_keyword(title):
    """Return a clean exact-model query; generic brand-only titles are deliberately ignored."""
    t = re.sub(r"\s+", " ", title).strip()
    storage = compact_storage(t)

    # Apple iPhone: keep generation, variant and storage when stated.
    m = re.search(r"\biphone\s*(se|x|xs|xr|1[1-7])\b(?:\s*(pro\s*max|pro|max|plus|mini))?", t, re.I)
    if m:
        model = f"Apple iPhone {m.group(1)}"
        if m.group(2):
            model += " " + re.sub(r"\s+", " ", m.group(2)).title()
        return model + (f" {storage}" if storage else "")

    # MacBook: model family + Apple silicon generation + storage where present.
    m = re.search(r"\bmacbook\s*(air|pro)\b", t, re.I)
    if m:
        chip = re.search(r"\b(m[1-5])\b", t, re.I)
        screen = re.search(r"\b(13|14|15|16)\s*(?:inch| pouces|″|”)?\b", t, re.I)
        if not chip and not screen and not storage:
            return None
        model = f"Apple MacBook {m.group(1).title()}"
        if chip:
            model += f" {chip.group(1).upper()}"
        if screen:
            model += f" {screen.group(1)} inch"
        return model + (f" {storage}" if storage else "")

    # iPad: require a named range and a model/size marker.
    m = re.search(r"\bipad\s*(pro|air|mini)?\b", t, re.I)
    if m and re.search(r"\b(m[1-5]|[789]|10|11|12|13)\b", t, re.I):
        model = "Apple iPad"
        if m.group(1):
            model += " " + m.group(1).title()
        chip = re.search(r"\b(m[1-5])\b", t, re.I)
        gen = re.search(r"\b(7|8|9|10|11|12|13)\s*(?:e|ème|th)?\s*(?:generation|génération)?\b", t, re.I)
        if chip:
            model += " " + chip.group(1).upper()
        elif gen:
            model += " " + gen.group(1) + "th generation"
        return model + (f" {storage}" if storage else "")

    # Apple Watch and AirPods.
    m = re.search(r"\bapple\s*watch\s*(?:series\s*)?([6789]|10|11|ultra\s*2?)\b", t, re.I)
    if m:
        return "Apple Watch Series " + m.group(1).title()
    m = re.search(r"\bairpods\s*(pro|max)?\b", t, re.I)
    if m and m.group(1):
        gen = re.search(r"\b(1|2|3)\s*(?:e|ème|nd|rd|th)?\s*(?:generation|génération|gen)?\b", t, re.I)
        if not gen:
            return None
        query = "Apple AirPods " + m.group(1).title()
        if gen:
            query += " " + gen.group(1) + " generation"
        return query

    # Dyson vacuum cleaners and hair tools.
    if re.search(r"\bdyson\b", t, re.I):
        m = re.search(r"\b(v[6789]|v1[0123456]|gen5\s*detect|outsize|supersonic|airwrap)\b", t, re.I)
        if m:
            model = re.sub(r"\s+", " ", m.group(1)).upper() if m.group(1).lower().startswith("v") else m.group(1).title()
            return f"Dyson {model}"

    # DJI drones and cameras.
    if re.search(r"\bdji\b", t, re.I):
        m = re.search(r"\b(mini\s*[2345]\s*(?:pro)?|mavic\s*(?:3\s*pro|3\s*classic|3|air\s*[234]|2\s*pro)|air\s*[234]\s*s?|osmo\s*(?:pocket\s*[234]|action\s*[2345]))\b", t, re.I)
        if m:
            return "DJI " + re.sub(r"\s+", " ", m.group(1)).title()

    # Sonos: prioritize recent speaker and home-cinema generations.
    if re.search(r"\bsonos\b", t, re.I):
        m = re.search(r"\b(era\s*(?:100|300)|move\s*2|roam\s*2|arc\s*ultra|beam\s*(?:gen\s*2|2)|sub\s*4|ray)\b", t, re.I)
        if m:
            return "Sonos " + re.sub(r"\s+", " ", m.group(1)).title()

    # GoPro.
    m = re.search(r"\bgopro\s*(?:hero\s*)?(8|9|10|11|12|13)\b", t, re.I)
    if m:
        return f"GoPro HERO{m.group(1)}"

    # Nintendo.
    m = re.search(r"\b(?:nintendo\s*)?switch\s*(oled|lite|v2)?\b", t, re.I)
    if m and m.group(1):
        variant = " " + m.group(1).upper()
        return "Nintendo Switch" + variant

    # Steam Deck.
    if re.search(r"\bsteam\s*deck\b", t, re.I):
        variant = " OLED" if re.search(r"\boled\b", t, re.I) else ""
        if not variant and not storage:
            return None
        return "Valve Steam Deck" + variant + (f" {storage}" if storage else "")

    # Sony headphones and PlayStation.
    m = re.search(r"\bwh[- ]?1000\s*xm\s*([456])\b", t, re.I)
    if m:
        return f"Sony WH-1000XM{m.group(1)}"
    m = re.search(r"\bplaystation\s*5\b|\bps5\b", t, re.I)
    if m:
        return "Sony PlayStation 5"

    # Samsung Galaxy phones.
    m = re.search(r"\b(?:samsung\s*)?(?:galaxy\s*)?(s\d{2}\s*(?:ultra|plus|fe)?|z\s*fold\s*\d?|z\s*flip\s*\d?)\b", t, re.I)
    if m and re.search(r"\b(samsung|galaxy)\b", t, re.I):
        return "Samsung Galaxy " + re.sub(r"\s+", " ", m.group(1)).upper()

    # Bose noise-cancelling headphones.
    if re.search(r"\bbose\b", t, re.I):
        m = re.search(r"\b(quietcomfort\s*ultra|quietcomfort\s*(?:35|45)|qc\s*(?:35|45|ultra))\b", t, re.I)
        if m:
            return "Bose " + re.sub(r"\s+", " ", m.group(1)).title()

    return None

def extract_items(html):
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.select('a[href*="/items/"]'):
        href = a.get("href", "")
        if not re.search(r"/items/\d+", href):
            continue
        url = href if href.startswith("http") else "https://www.vinted.fr" + href
        title = a.get("title") or a.get_text(" ", strip=True)
        if not title or len(title) < 5 or is_accessory_or_broken(title):
            continue
        parent = a
        for _ in range(5):
            if parent.parent:
                parent = parent.parent
        text = parent.get_text(" ", strip=True)
        match = re.search(r"(\d[\d\s]*[,\.]\d{2})\s*€", text)
        if not match:
            continue
        price = float(match.group(1).replace(" ", "").replace(",", "."))
        found[url] = {"title": title[:180], "price": price, "url": url}
    return list(found.values())

def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight

def normalize_title_tokens(value):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(value).casefold()).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"\b(\d+)\s*(gb|go)\b", r"\1gb", text)
    text = re.sub(r"\b(\d+)\s*tb\b", r"\1tb", text)
    text = re.sub(r"\b(\d+)(st|nd|rd|th)\b", r"\1", text)
    return set(re.sub(r"[^a-z0-9]+", " ", text).split())

def clean_sold_comps(data, query):
    """Only keep completed, used, private-seller EUR transactions from the last 90 days."""
    items = data.get("items", []) if isinstance(data, dict) else []
    anchor = normalize_title_tokens(query)
    ignored_phrases = (
        "for parts", "not working", "broken", "parts only", "case only",
        "battery only", "charger only", "replacement", "spare part",
        "pour pieces", "pour pièces", "ne fonctionne pas", "hs"
    )
    sales = []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=SOLD_LOOKBACK_DAYS)).date()
    for row in items:
        title = str(row.get("title") or "")
        if is_accessory_or_broken(title):
            continue
        title_tokens = normalize_title_tokens(title)
        title_norm = " ".join(title_tokens)
        if any(phrase in title_norm for phrase in ignored_phrases):
            continue
        if row.get("listingType") != "sold":
            continue
        if str(row.get("soldCurrency", "")).upper() != "EUR":
            continue
        if row.get("sellerType") != "private":
            continue
        condition = str(row.get("condition") or "").casefold()
        condition_id = row.get("conditionId")
        if condition_id is not None:
            if condition_id != 3000:
                continue
        elif not any(word in condition for word in ("occasion", "used", "pre-owned")):
            continue
        ended = str(row.get("endedAt") or "")[:10]
        try:
            ended_date = datetime.strptime(ended, "%Y-%m-%d").date()
        except ValueError:
            continue
        if ended_date < cutoff:
            continue

        price = None
        if row.get("bestOfferAccepted") is True:
            if row.get("acceptedOfferPriceStatus") == "found" and str(row.get("acceptedOfferPriceCurrency", "")).upper() == "EUR":
                try:
                    price = float(row.get("acceptedOfferPrice"))
                except (TypeError, ValueError):
                    price = None
            # Never use the displayed asking price as a substitute for an undisclosed accepted offer.
        else:
            try:
                price = float(row.get("soldPrice"))
            except (TypeError, ValueError):
                price = None
        if price is None or price <= 0:
            continue

        # Ignore results that are obviously a different model when the title has enough detail.
        model_tokens = anchor - {
            "apple", "samsung", "dji", "dyson", "sony", "bose", "nintendo", "valve",
            "generation", "gen", "inch", "series"
        }
        # Exact model identifiers (e.g. iPhone 15 Pro Max, Mini 4 Pro, V15) must all match.
        if not model_tokens or not model_tokens.issubset(title_tokens):
            continue

        sales.append({
            "title": title[:140],
            "price": round(price, 2),
            "date": ended,
            "url": row.get("url"),
            "condition": row.get("condition"),
        })
    sales.sort(key=lambda item: item["date"], reverse=True)
    prices = [item["price"] for item in sales]
    if len(prices) < MIN_SOLD_COMPS:
        return {
            "status": "insufficient",
            "sample_count": len(prices),
            "sales": sales[:3],
            "cached_at": datetime.now(timezone.utc).isoformat(),
            "query": query,
        }
    return {
        "status": "ok",
        "query": query,
        "sample_count": len(prices),
        "median": round(median(prices), 2),
        "p25": round(percentile(prices, 0.25), 2),
        "p75": round(percentile(prices, 0.75), 2),
        "oldest_sale": min(item["date"] for item in sales),
        "newest_sale": max(item["date"] for item in sales),
        "sales": sales[:5],
        "cached_at": datetime.now(timezone.utc).isoformat(),
    }

def fetch_sold_comps(query):
    if not SOLD_API_KEY:
        return {"status": "missing_api_key", "query": query}
    params = {
        "keyword": query,
        "ebaySite": "ebay.fr",
        "count": 240,
        "itemCondition": "used",
        "sellerType": "private",
        "sold": "true",
        "soldAfter": (datetime.now(timezone.utc) - timedelta(days=SOLD_LOOKBACK_DAYS)).date().isoformat(),
        "bestOfferPrice": "true",
    }
    for attempt in range(1, 4):
        try:
            response = requests.get(
                "https://api.compsniper.com/v1/scrape",
                headers={**SOLD_HEADERS, "Authorization": f"Bearer {SOLD_API_KEY}"},
                params=params,
                timeout=(15, 75),
            )
            try:
                body = response.json()
            except ValueError:
                body = {}
            if response.status_code in (401, 402, 403):
                print("CompSniper API key rejected: verify the COMPSNIPER_API_KEY GitHub secret.")
                return {"status": "auth_error", "query": query}
            if response.status_code == 429:
                code = body.get("code")
                if code == "quota_exceeded":
                    print("CompSniper monthly quota exhausted; stopping sold-price lookups for this month.")
                    return {"status": "quota_exhausted", "query": query}
                if code == "rate_limited" and attempt < 3:
                    delay = min(float(response.headers.get("Retry-After", body.get("retry_after", 10))), 30)
                    time.sleep(max(delay, 1))
                    continue
            if response.status_code in (500, 502, 503) and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            response.raise_for_status()
            if body.get("matchQuality") == "similar":
                print(f"CompSniper returned only similar matches for {query}; refusing to price it as an exact match.")
                return {"status": "insufficient", "sample_count": 0, "sales": [], "cached_at": datetime.now(timezone.utc).isoformat(), "query": query}
            return clean_sold_comps(body, query)
        except requests.RequestException as exc:
            print(f"Sold-price lookup failed for {query}: {type(exc).__name__}: {exc}")
            if attempt < 3:
                time.sleep(2 ** attempt)
    return {"status": "error", "query": query}

def get_sold_comps(query, state, lookups_this_run):
    now = datetime.now(timezone.utc)
    cached = state.setdefault("models", {}).get(query)
    if cached:
        try:
            age = now - datetime.fromisoformat(cached["cached_at"])
            if age <= timedelta(days=SOLD_CACHE_DAYS):
                return cached, lookups_this_run
        except (KeyError, ValueError, TypeError):
            pass

    if not SOLD_API_KEY:
        return {"status": "missing_api_key", "query": query}, lookups_this_run
    today = now.strftime("%Y-%m-%d")
    if state.get("daily_date") != today:
        state["daily_date"] = today
        state["daily_requests_used"] = 0
    if state.get("daily_requests_used", 0) >= SOLD_DAILY_BUDGET:
        return {"status": "daily_budget_exhausted", "query": query}, lookups_this_run
    if state.get("requests_used", 0) >= SOLD_MONTHLY_BUDGET:
        return {"status": "local_budget_exhausted", "query": query}, lookups_this_run
    if lookups_this_run >= SOLD_LOOKUPS_PER_RUN:
        return {"status": "run_lookup_limit", "query": query}, lookups_this_run

    result = fetch_sold_comps(query)
    if result.get("status") not in ("error", "missing_api_key", "auth_error", "quota_exhausted"):
        state.setdefault("models", {})[query] = result
        state["requests_used"] = int(state.get("requests_used", 0)) + 1
        state["daily_requests_used"] = int(state.get("daily_requests_used", 0)) + 1
        lookups_this_run += 1
    return result, lookups_this_run

def telegram(message, vinted_url, comparable_sales):
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram secrets missing: TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID")
    keyboard = [[{"text": "↗️ Ouvrir l'annonce Vinted", "url": vinted_url}]]
    sale_buttons = []
    for sale in comparable_sales[:2]:
        if isinstance(sale.get("url"), str) and sale["url"].startswith("https://"):
            sale_buttons.append({
                "text": f"Vente eBay {sale['price']:.0f} € · {sale['date']}",
                "url": sale["url"],
            })
    if sale_buttons:
        keyboard.append(sale_buttons)
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": False,
        "reply_markup": json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False),
    }
    for attempt in range(1, 4):
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data=payload,
                timeout=(10, 30),
            )
            response.raise_for_status()
            result = response.json()
            if result.get("ok"):
                return True
            raise RuntimeError("Telegram API returned ok=false")
        except (requests.RequestException, RuntimeError) as exc:
            print(f"Telegram send attempt {attempt}/3 failed: {type(exc).__name__}: {exc}")
            if attempt < 3:
                time.sleep(2 ** attempt)
    return False

def main():
    urls = load_json(URLS_FILE, [])
    if not isinstance(urls, list) or not urls:
        raise SystemExit("search_urls.json must contain a JSON list.")

    month = datetime.now(timezone.utc).strftime("%Y-%m")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sold_state = load_json(SOLD_CACHE_FILE, {"month": month, "requests_used": 0, "daily_date": today, "daily_requests_used": 0, "models": {}})
    if sold_state.get("month") != month:
        sold_state = {"month": month, "requests_used": 0, "daily_date": today, "daily_requests_used": 0, "models": sold_state.get("models", {})}
    elif sold_state.get("daily_date") != today:
        sold_state["daily_date"] = today
        sold_state["daily_requests_used"] = 0
    seen = load_json(SEEN_FILE, {})
    evaluated = load_json(EVALUATED_FILE, {})

    print(f"Starting scheduled scan: {len(urls)} Vinted searches.")
    if not SOLD_API_KEY:
        print("COMPSNIPER_API_KEY is missing: Vinted listings will be scanned, but sold-price alerts are disabled until the GitHub secret is added.")

    all_items = {}
    for index, url in enumerate(urls):
        print(f"Fetching Vinted search {index+1}/{len(urls)}: {url}")
        try:
            response = requests.get(url, headers=HEADERS, timeout=25)
            print(f"HTTP {response.status_code}")
            if response.status_code in (403, 429, 503):
                print("Vinted rate limit/access restriction; skipping this page.")
                continue
            response.raise_for_status()
            for item in extract_items(response.text):
                all_items[item["url"]] = item
        except Exception as exc:
            print(f"Vinted fetch/parse error: {type(exc).__name__}: {exc}")
        if index < len(urls)-1:
            time.sleep(4)

    listings = list(all_items.values())
    candidates = []
    for item in listings:
        key = item_id(item["url"])
        if key in seen:
            continue
        previous = evaluated.get(key)
        if previous and abs(float(previous.get("price", -1)) - item["price"]) < 0.01:
            try:
                last_checked = datetime.fromisoformat(previous.get("at", ""))
                if datetime.now(timezone.utc) - last_checked < timedelta(hours=24):
                    continue
            except (ValueError, TypeError):
                pass
        query = sold_search_keyword(item["title"])
        if not query:
            continue
        candidates.append((query, item, key))

    # Process unique model searches. The saved 14-day cache and monthly budget protect
    # the free sold-price API quota while the listing scanner continues on schedule.
    query_results = {}
    lookups_this_run = 0
    for query, _, _ in candidates:
        if query in query_results:
            continue
        result, lookups_this_run = get_sold_comps(query, sold_state, lookups_this_run)
        query_results[query] = result
        if result.get("status") in ("quota_exhausted", "auth_error", "daily_budget_exhausted", "local_budget_exhausted"):
            break
        if result.get("status") == "run_lookup_limit":
            continue

    alert_count = 0
    skipped_insufficient = 0
    skipped_below_threshold = 0
    for query, item, key in candidates:
        comps = query_results.get(query, {"status": "run_lookup_limit"})
        if comps.get("status") != "ok" or int(comps.get("sample_count", 0)) < MIN_SOLD_COMPS:
            if comps.get("status") == "insufficient":
                skipped_insufficient += 1
                evaluated[key] = {"price": item["price"], "at": datetime.now(timezone.utc).isoformat()}
            continue

        market = float(comps["median"])
        gap = market - item["price"]
        discount = (gap / market * 100) if market > 0 else 0
        if gap < MIN_GAP_EUR or discount < MIN_DISCOUNT:
            skipped_below_threshold += 1
            evaluated[key] = {"price": item["price"], "at": datetime.now(timezone.utc).isoformat()}
            continue

        message = (
            f"💎 GROSSE OPPORTUNITÉ À VÉRIFIER\n"
            f"{item['title']}\n"
            f"Prix Vinted : {item['price']:.2f} €\n"
            f"Médiane des ventes réelles eBay.fr : {market:.2f} €\n"
            f"Fourchette centrale des ventes (P25–P75) : {comps['p25']:.2f}–{comps['p75']:.2f} €\n"
            f"Écart brut estimé : {gap:.2f} € ({discount:.0f} %)\n"
            f"Échantillon : {comps['sample_count']} ventes d'occasion, vendeurs particuliers, sur {SOLD_LOOKBACK_DAYS} jours\n"
            f"Modèle comparé : {query}\n"
            f"Ventes observées : {comps.get('oldest_sale')} à {comps.get('newest_sale')}\n"
            "Écart brut avant frais, port, protection acheteur, éventuelle remise en état et frais de revente. "
            "Comparer l'état, la capacité, les accessoires et l'authenticité avant achat."
        )
        if telegram(message, item["url"], comps.get("sales", [])):
            seen[key] = datetime.now(timezone.utc).isoformat()
            evaluated[key] = {"price": item["price"], "at": datetime.now(timezone.utc).isoformat()}
            alert_count += 1
        else:
            print(f"Telegram failed; listing will be retried next scan: {item['url']}")
        time.sleep(1)

    save_json(SEEN_FILE, seen)
    save_json(EVALUATED_FILE, evaluated)
    save_json(SOLD_CACHE_FILE, sold_state)
    print(
        f"Finished. Vinted listings parsed: {len(listings)}; eligible model candidates: {len(candidates)}; "
        f"Telegram alerts: {alert_count}; insufficient sold samples: {skipped_insufficient}; "
        f"below profit thresholds: {skipped_below_threshold}; sold API requests used this month: "
        f"{sold_state.get('requests_used', 0)}/{SOLD_MONTHLY_BUDGET}; today "
        f"{sold_state.get('daily_requests_used', 0)}/{SOLD_DAILY_BUDGET}."
    )

if __name__ == "__main__":
    main()
