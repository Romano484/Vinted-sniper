#!/usr/bin/env python3
"""LEGO Technic deal radar: rotating public Vinted searches + low-frequency RSS fallback."""
import hashlib
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

SOURCES = Path("lego_sources.json")
SEEN = Path("lego_seen.json")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()

MAX_AGE_HOURS = float(os.getenv("LEGO_MAX_AGE_HOURS", "24"))
MAX_LISTING_PRICE = float(os.getenv("LEGO_MAX_LISTING_PRICE_EUR", "120"))
MIN_PIECES = int(os.getenv("LEGO_MIN_PIECES", "2500"))
MIN_GROSS_GAP = float(os.getenv("LEGO_MIN_GROSS_GAP_EUR", "150"))
MAX_ALERTS_PER_RUN = int(os.getenv("LEGO_MAX_ALERTS_PER_RUN", "2"))
MAX_ALERTS_PER_DAY = int(os.getenv("LEGO_MAX_ALERTS_PER_DAY", "5"))
VINTED_BATCH_SIZE = max(1, int(os.getenv("LEGO_VINTED_BATCH_SIZE", "3")))
VINTED_MAX_ITEMS_PER_PAGE = max(1, int(os.getenv("LEGO_VINTED_MAX_ITEMS_PER_PAGE", "40")))
RSS_INTERVAL_MINUTES = max(5, int(os.getenv("LEGO_RSS_INTERVAL_MINUTES", "30")))
SEEN_TTL_DAYS = max(1, int(os.getenv("LEGO_SEEN_TTL_DAYS", "21")))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.7",
    "Cache-Control": "no-cache",
}

# Approximate historical French retail prices, not current second-hand valuations.
# The displayed gap is therefore a screening signal, never guaranteed resale profit.
SETS = {
    "42115": {"name": "Lamborghini Sián FKP 37", "pieces": 3696, "retail": 370,
              "aliases": ("lamborghini sian", "sian fkp", "sian fkp 37")},
    "42083": {"name": "Bugatti Chiron", "pieces": 3599, "retail": 370,
              "aliases": ("bugatti chiron",)},
    "42143": {"name": "Ferrari Daytona SP3", "pieces": 3778, "retail": 450,
              "aliases": ("ferrari daytona", "daytona sp3")},
    "42172": {"name": "McLaren P1", "pieces": 3893, "retail": 450,
              "aliases": ("mclaren p1",)},
    "42056": {"name": "Porsche 911 GT3 RS", "pieces": 2704, "retail": 300,
              "aliases": ("porsche 911 gt3", "gt3 rs")},
    "42100": {"name": "Liebherr R 9800", "pieces": 4108, "retail": 450,
              "aliases": ("liebherr r 9800", "liebherr 9800")},
    "42131": {"name": "Cat D11 Bulldozer", "pieces": 3854, "retail": 450,
              "aliases": ("cat d11", "caterpillar d11", "d11 bulldozer")},
    "42146": {"name": "Liebherr LR 11000", "pieces": 2883, "retail": 680,
              "aliases": ("liebherr lr 11000", "lr 11000")},
    "42110": {"name": "Land Rover Defender", "pieces": 2573, "retail": 200,
              "aliases": ("land rover defender",)},
    "42177": {"name": "Mercedes-Benz G 500", "pieces": 2891, "retail": 250,
              "aliases": ("mercedes g 500", "g 500", "classe g 500")},
}

BLOCK_PATTERN = re.compile(
    r"\b(compatible|inspire de|notice seule|boite vide|pieces seules|"
    r"non officiel|clone|fake|contrefacon|reproduction|pour pieces)\b", re.I
)


def utcnow():
    return datetime.now(timezone.utc)


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize(value):
    value = unicodedata.normalize("NFKD", str(value).lower())
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def find_set(text):
    """Return a known high-end set code, matching either its reference or a model alias."""
    normalized = normalize(text)
    for code, data in SETS.items():
        if re.search(r"(?<!\d)" + re.escape(code) + r"(?!\d)", normalized):
            return code
    for code, data in SETS.items():
        for alias in data["aliases"]:
            if re.search(r"(?<![a-z0-9])" + re.escape(normalize(alias)) + r"(?![a-z0-9])", normalized):
                return code
    return None


def price_from(text):
    """Extract a euro amount in either '49,90 €' or '€ 49.90' form."""
    text = str(text).replace("\u202f", " ").replace("\u00a0", " ")
    number = r"(?:\d{1,3}(?:[ .]\d{3})+(?:[,.]\d{1,2})?|\d+(?:[,.]\d{1,2})?)"
    match = re.search(r"€\s*(" + number + r")|(" + number + r")\s*(?:€|EUR)(?![A-Za-z])", text, re.I)
    if not match:
        # EUR followed by punctuation/end is also common in extracted cards.
        match = re.search(r"(" + number + r")\s*EUR\b", text, re.I)
    if not match:
        return None
    raw = match.group(1) or match.group(2)
    raw = raw.strip().replace(" ", "")
    if "," in raw and "." in raw:
        decimal = "," if raw.rfind(",") > raw.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        raw = raw.replace(thousands, "").replace(decimal, ".")
    elif "," in raw:
        raw = raw.replace(",", ".")
    elif raw.count(".") > 1:
        parts = raw.split(".")
        raw = "".join(parts[:-1]) + "." + parts[-1]
    try:
        value = float(raw)
        return value if 1 <= value <= 10000 else None
    except ValueError:
        return None


def date_of(entry):
    for tag in (
        "pubDate", "published", "updated",
        "{http://www.w3.org/2005/Atom}published",
        "{http://www.w3.org/2005/Atom}updated",
    ):
        raw = entry.findtext(tag)
        if not raw:
            continue
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (ValueError, TypeError):
                pass
    return None


def vinted_search_urls():
    queries = [
        "LEGO Technic 42115", "LEGO Technic 42083", "LEGO Technic 42143",
        "LEGO Technic 42172", "LEGO Technic 42100", "LEGO Technic 42131",
        "LEGO Technic 42146", "LEGO Technic 42056", "LEGO Technic 42177",
    ]
    return [
        ("Vinted: " + query,
         "https://www.vinted.fr/catalog?search_text=" + requests.utils.quote(query))
        for query in queries
    ]


def _card_text_and_price(anchor):
    """Find the smallest nearby card container that exposes a usable price."""
    node = anchor
    fallback_text = ""
    for _ in range(8):
        if node is None:
            break
        text = node.get_text(" ", strip=True)
        if text and len(text) <= 2500:
            fallback_text = text
            price_nodes = node.select(
                '[data-testid*="price"], [class*="price"], [class*="Price"]'
            )
            for price_node in price_nodes:
                found = price_from(price_node.get_text(" ", strip=True))
                if found is not None:
                    return text, found
            found = price_from(text)
            if found is not None:
                return text, found
        node = node.parent
    return fallback_text, price_from(fallback_text)


def parse_vinted_page(url):
    """Read publicly visible catalogue cards; no login or challenge bypass."""
    response = requests.get(url, headers=HEADERS, timeout=(8, 20))
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    items = {}
    for anchor in soup.select('a[href*="/items/"]'):
        href = anchor.get("href", "").strip()
        if not href:
            continue
        full_url = "https://www.vinted.fr" + href if href.startswith("/") else href
        parsed = urlparse(full_url)
        if parsed.netloc not in ("www.vinted.fr", "vinted.fr") or "/items/" not in parsed.path:
            continue
        card_text, card_price = _card_text_and_price(anchor)
        title = anchor.get_text(" ", strip=True) or anchor.get("title", "")
        if not title:
            image = anchor.find("img", alt=True)
            title = image.get("alt", "") if image else ""
        if not title:
            title = card_text[:180]
        if not card_text:
            card_text = title
        items[full_url] = {
            "title": title.strip(),
            "text": card_text,
            "url": full_url,
            "price": card_price,
        }
    return list(items.values()), response.status_code


def image_of(url):
    try:
        response = requests.get(url, headers=HEADERS, timeout=(5, 12))
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for attrs in ({"property": "og:image"}, {"name": "twitter:image"}):
            meta = soup.find("meta", attrs=attrs)
            if meta and meta.get("content", "").startswith("http"):
                return meta["content"]
    except requests.RequestException as exc:
        print("Image unavailable:", type(exc).__name__, str(exc)[:160])
    return None


def send_telegram(message, image_url=None):
    if not TOKEN or not CHAT:
        print("TELEGRAM SKIP: missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID secret")
        return False
    try:
        if image_url:
            try:
                image_response = requests.get(image_url, headers=HEADERS, timeout=(5, 12))
                image_response.raise_for_status()
                content_type = image_response.headers.get("content-type", "")
                if content_type.startswith("image/") and len(image_response.content) < 8_000_000:
                    result = requests.post(
                        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                        data={"chat_id": CHAT, "caption": message[:1024]},
                        files={"photo": ("lego.jpg", image_response.content, content_type)},
                        timeout=(5, 20),
                    )
                    result.raise_for_status()
                    return True
            except requests.RequestException as exc:
                print("Telegram photo fallback:", type(exc).__name__, str(exc)[:160])
        result = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            data={"chat_id": CHAT, "text": message, "disable_web_page_preview": True},
            timeout=(5, 20),
        )
        result.raise_for_status()
        return True
    except requests.RequestException as exc:
        print("TELEGRAM ERROR:", type(exc).__name__, str(exc)[:200])
        return False


def prune_seen(seen):
    cutoff = utcnow().timestamp() - SEEN_TTL_DAYS * 86400
    keep_meta = {"__vinted_cursor", "__last_rss_scan", "__vinted_cooldown_until", "__vinted_backoff_minutes"}
    cleaned = {}
    for key, value in seen.items():
        if key in keep_meta or key.startswith("__alerts_"):
            cleaned[key] = value
            continue
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
            if stamp >= cutoff:
                cleaned[key] = value
        except (AttributeError, ValueError, TypeError):
            continue
    return cleaned


def mark_seen(seen, key):
    seen[key] = utcnow().isoformat()


def evaluate_listing(item, source, seen, counters):
    title = item["title"]
    text = item["text"]
    link = item["url"]
    key = hashlib.sha256((link + "|" + title).encode("utf-8")).hexdigest()
    if key in seen:
        counters["already_seen"] += 1
        return False
    combined = title + " " + text
    code = find_set(combined)
    if not code:
        counters["no_known_set"] += 1
        mark_seen(seen, key)
        return False
    counters["known_set_match"] += 1
    if BLOCK_PATTERN.search(normalize(combined)):
        counters["blocked_or_incomplete"] += 1
        mark_seen(seen, key)
        return False
    details = SETS[code]
    if details["pieces"] < MIN_PIECES:
        counters["below_piece_threshold"] += 1
        mark_seen(seen, key)
        return False
    price = item.get("price")
    if price is None:
        price = price_from(text + " " + title)
    if price is None:
        counters["price_not_read"] += 1
        # Do not mark as seen: a later run may expose a better-rendered card.
        return False
    counters["price_read"] += 1
    if price > MAX_LISTING_PRICE:
        counters["over_max_price"] += 1
        mark_seen(seen, key)
        return False
    gap = details["retail"] - price
    if gap < MIN_GROSS_GAP:
        counters["gap_below_threshold"] += 1
        mark_seen(seen, key)
        return False
    counters["eligible"] += 1
    if counters["alerts_sent"] >= MAX_ALERTS_PER_RUN or counters["daily_alerts"] >= MAX_ALERTS_PER_DAY:
        counters["quota_limited"] += 1
        return False
    message = (
        f"💎 LEGO TECHNIC — BON PLAN À VÉRIFIER ({source})\n"
        f"{code} · {details['name']} · {details['pieces']:,} pièces\n"
        f"Prix annoncé : {price:.2f} €\n"
        f"Référence neuf historique indicative : ~{details['retail']:.0f} €\n"
        f"Écart brut théorique : {gap:.0f} € (seuil {MIN_GROSS_GAP:.0f} €)\n"
        f"{title}\n{link}\n\n"
        "Attention : écart au prix neuf historique, pas bénéfice garanti. "
        "Vérifie l'authenticité, la complétude, l'état, les ventes réellement conclues "
        "et les frais avant achat."
    )
    if send_telegram(message, image_of(link)):
        mark_seen(seen, key)
        counters["alerts_sent"] += 1
        counters["daily_alerts"] += 1
        return True
    counters["telegram_failed"] += 1
    return False


def scan_vinted(seen, counters):
    cooldown_raw = seen.get("__vinted_cooldown_until")
    if cooldown_raw:
        try:
            cooldown_until = datetime.fromisoformat(cooldown_raw.replace("Z", "+00:00"))
            if cooldown_until.tzinfo is None:
                cooldown_until = cooldown_until.replace(tzinfo=timezone.utc)
            if utcnow() < cooldown_until.astimezone(timezone.utc):
                remaining = int((cooldown_until.astimezone(timezone.utc) - utcnow()).total_seconds() // 60) + 1
                print(f"VINTED PAUSED: server previously returned 403/429; retry in about {remaining} min.")
                return
        except (ValueError, TypeError):
            seen.pop("__vinted_cooldown_until", None)

    searches = vinted_search_urls()
    cursor = int(seen.get("__vinted_cursor", 0)) % len(searches)
    batch_size = min(VINTED_BATCH_SIZE, len(searches))
    selected = [searches[(cursor + index) % len(searches)] for index in range(batch_size)]
    seen["__vinted_cursor"] = (cursor + batch_size) % len(searches)
    run_links = set()
    for source_name, search_url in selected:
        try:
            items, status = parse_vinted_page(search_url)
            counters["vinted_pages_ok"] += 1
            counters["vinted_items_raw"] += len(items)
            seen.pop("__vinted_cooldown_until", None)
            seen["__vinted_backoff_minutes"] = 30
            print(f"VINTED OK: {source_name} — HTTP {status}, {len(items)} liens uniques")
            for item in items[:VINTED_MAX_ITEMS_PER_PAGE]:
                if item["url"] in run_links:
                    counters["duplicate_in_run"] += 1
                    continue
                run_links.add(item["url"])
                counters["vinted_items_checked"] += 1
                evaluate_listing(item, "Vinted", seen, counters)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            counters["vinted_errors"] += 1
            print(f"VINTED HTTP ERROR: {source_name} — HTTP {status}: {str(exc)[:180]}")
            if status in (403, 429):
                backoff = min(max(int(seen.get("__vinted_backoff_minutes", 30)), 30), 360)
                seen["__vinted_cooldown_until"] = (utcnow() + timedelta(minutes=backoff)).isoformat()
                seen["__vinted_backoff_minutes"] = min(backoff * 2, 360)
                print(f"VINTED BACKOFF: no further Vinted requests for {backoff} minutes; no block bypass attempted.")
                break
        except requests.RequestException as exc:
            counters["vinted_errors"] += 1
            print(f"VINTED REQUEST ERROR: {source_name} — {type(exc).__name__}: {str(exc)[:180]}")
    print(
        f"VINTED SUMMARY: {counters['vinted_pages_ok']} pages OK, "
        f"{counters['vinted_items_raw']} liens récupérés, "
        f"{counters['vinted_items_checked']} annonces analysées, "
        f"{counters['known_set_match']} références reconnues, "
        f"{counters['price_read']} prix lus, {counters['eligible']} offres éligibles, "
        f"{counters['vinted_errors']} erreurs."
    )


def rss_due(seen):
    raw = seen.get("__last_rss_scan")
    if not raw:
        return True
    try:
        last = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        elapsed = (utcnow() - last.astimezone(timezone.utc)).total_seconds()
        return elapsed >= RSS_INTERVAL_MINUTES * 60
    except (ValueError, TypeError, AttributeError):
        return True


def scan_rss(sources, seen, counters):
    if not rss_due(seen):
        print(f"RSS SECONDARY: skipped (next check in the {RSS_INTERVAL_MINUTES}-minute cycle)")
        return
    for source in sources:
        name = source.get("name", "RSS")
        try:
            response = requests.get(source["url"], headers=HEADERS, timeout=(8, 18))
            response.raise_for_status()
            root = ET.fromstring(response.content)
            entries = root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for entry in entries[:60]:
                title = entry.findtext("title") or entry.findtext("{http://www.w3.org/2005/Atom}title") or ""
                link = entry.findtext("link") or ""
                if not link:
                    atom_link = entry.find("{http://www.w3.org/2005/Atom}link")
                    if atom_link is not None:
                        link = atom_link.attrib.get("href", "")
                parsed_url = urlparse(link)
                if parsed_url.netloc.endswith("bing.com") and parsed_url.path.endswith("/apiclick.aspx"):
                    target = parse_qs(parsed_url.query).get("url", [])
                    if target and target[0].startswith(("http://", "https://")):
                        link = target[0]
                description = (
                    entry.findtext("description")
                    or entry.findtext("{http://www.w3.org/2005/Atom}summary")
                    or ""
                )
                text = BeautifulSoup(title + " " + description, "html.parser").get_text(" ", strip=True)
                published = date_of(entry)
                if not published or (utcnow() - published).total_seconds() > MAX_AGE_HOURS * 3600:
                    continue
                counters["rss_recent"] += 1
                if not link:
                    continue
                item = {"title": title, "text": text, "url": link, "price": price_from(text)}
                evaluate_listing(item, name, seen, counters)
            counters["rss_sources_ok"] += 1
            print(f"RSS OK: {name} — {len(entries)} éléments, {len(entries[:60])} examinés")
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            counters["rss_errors"] += 1
            print(f"RSS HTTP ERROR: {name} — HTTP {status}: {str(exc)[:160]}")
        except (requests.RequestException, ET.ParseError, KeyError, TypeError) as exc:
            counters["rss_errors"] += 1
            print(f"RSS ERROR: {name} — {type(exc).__name__}: {str(exc)[:160]}")
    seen["__last_rss_scan"] = utcnow().isoformat()
    print(
        f"RSS SUMMARY: {counters['rss_sources_ok']} sources OK, "
        f"{counters['rss_recent']} résultats récents, {counters['rss_errors']} erreurs."
    )


def main():
    sources = read_json(SOURCES, [])
    if not isinstance(sources, list):
        raise ValueError("lego_sources.json must contain a JSON list")
    seen = read_json(SEEN, {})
    if not isinstance(seen, dict):
        seen = {}
    seen = prune_seen(seen)

    day_key = "__alerts_" + utcnow().strftime("%Y-%m-%d")
    counters = {
        "vinted_pages_ok": 0, "vinted_items_raw": 0, "vinted_items_checked": 0,
        "vinted_errors": 0, "rss_sources_ok": 0, "rss_recent": 0, "rss_errors": 0,
        "no_known_set": 0, "known_set_match": 0, "blocked_or_incomplete": 0,
        "below_piece_threshold": 0, "price_not_read": 0, "price_read": 0,
        "over_max_price": 0, "gap_below_threshold": 0, "eligible": 0,
        "alerts_sent": 0, "daily_alerts": int(seen.get(day_key, 0)),
        "quota_limited": 0, "telegram_failed": 0, "already_seen": 0,
        "duplicate_in_run": 0,
    }

    print(
        "LEGO RADAR CONFIG: "
        f"Vinted batch={VINTED_BATCH_SIZE}/{len(vinted_search_urls())} searches per run; "
        f"RSS interval={RSS_INTERVAL_MINUTES} min; "
        f"max listing={MAX_LISTING_PRICE:.0f} EUR; "
        f"min gross gap={MIN_GROSS_GAP:.0f} EUR; "
        f"min pieces={MIN_PIECES}; "
        f"alert quotas={MAX_ALERTS_PER_RUN}/run, {MAX_ALERTS_PER_DAY}/day."
    )

    scan_vinted(seen, counters)
    scan_rss(sources, seen, counters)
    seen[day_key] = counters["daily_alerts"]
    write_json(SEEN, seen)
    print(
        "LEGO RADAR FINAL: "
        f"Vinted {counters['vinted_pages_ok']} pages OK / "
        f"{counters['vinted_items_raw']} links / "
        f"{counters['vinted_items_checked']} analyzed; "
        f"{counters['known_set_match']} set matches / "
        f"{counters['price_read']} prices read / "
        f"{counters['eligible']} eligible / "
        f"{counters['alerts_sent']} alerts sent; "
        f"RSS {counters['rss_sources_ok']} sources OK / "
        f"{counters['rss_recent']} recent results / "
        f"{counters['rss_errors']} errors."
    )


if __name__ == "__main__":
    main()
