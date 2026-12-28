#!/usr/bin/env python3
"""PriceGlitch Radar — monitor configured product pages for unusually low prices.

This deliberately monitors user-configured product URLs and reference prices.
It does not claim to search every shop on the internet or guarantee an error price.
"""
import json
import os
import re
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

WATCH_FILE = Path("priceglitch_watchlist.json")
SEEN_FILE = Path("priceglitch_seen.json")
HISTORY_FILE = Path("priceglitch_history.json")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().replace("%0A", "").replace("%0D", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
MIN_DROP_PERCENT = float(os.getenv("PRICEGLITCH_MIN_DROP_PERCENT", "40"))
MIN_SAVING_EUR = float(os.getenv("PRICEGLITCH_MIN_SAVING_EUR", "100"))
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36", "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.7"}

def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default

def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def parse_price(value):
    if value is None:
        return None
    s = str(value).strip().replace("\\u00a0", " ").replace("\u202f", " ").replace(",", ".")
    match = re.search(r"(?<![\\d])(?:\\d{1,3}(?:[ .]\\d{3})+|\\d+)(?:\\.\\d{1,2})?", s)
    if not match:
        return None
    try:
        price = float(re.sub(r"[ .]", "", match.group(0)) if re.fullmatch(r"\\d{1,3}(?:[ .]\\d{3})+", match.group(0)) else match.group(0))
        return price if 0.01 <= price <= 100000 else None
    except ValueError:
        return None

def extract_price(html):
    soup = BeautifulSoup(html, "html.parser")
    # Prefer product structured data (often most reliable) and standard ecommerce metadata.
    for node in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(node.string or node.get_text())
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop()
            if isinstance(obj, dict):
                if isinstance(obj.get("@graph"), list):
                    stack.extend(obj["@graph"])
                offers = obj.get("offers")
                offers = offers if isinstance(offers, list) else [offers]
                for offer in offers:
                    if isinstance(offer, dict):
                        price = parse_price(offer.get("price") or offer.get("lowPrice"))
                        currency = offer.get("priceCurrency", "EUR")
                        if price and currency == "EUR":
                            return price
                stack.extend(x for x in obj.values() if isinstance(x, (dict, list)) and x is not offers)
            elif isinstance(obj, list):
                stack.extend(obj)
    for selector in [
        ("meta", {"property": "product:price:amount"}),
        ("meta", {"itemprop": "price"}),
        ("meta", {"name": "price"}),
    ]:
        tag = soup.find(selector[0], selector[1])
        if tag:
            price = parse_price(tag.get("content") or tag.get("value"))
            if price:
                currency_tag = soup.find("meta", attrs={"property": "product:price:currency"})
                currency = currency_tag.get("content", "EUR") if currency_tag else "EUR"
                if currency == "EUR":
                    return price
    for attr in ["data-price", "data-product-price"]:
        tag = soup.find(attrs={attr: True})
        if tag:
            price = parse_price(tag.get(attr))
            if price:
                return price
    return None

def fetch_price(url):
    host = urlparse(url).netloc.lower()
    if not host or urlparse(url).scheme not in ("http", "https"):
        raise ValueError("URL produit invalide")
    response = requests.get(url, headers=HEADERS, timeout=20)
    response.raise_for_status()
    price = extract_price(response.text)
    if price is None:
        raise ValueError(f"Prix introuvable (page bloquée ou prix non exposé dans le HTML de {host})")
    return price

def telegram(message):
    if not TOKEN or not CHAT_ID:
        print("Telegram non configuré : TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID manquants.")
        return False
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": False}, timeout=15)
        r.raise_for_status()
        return True
    except requests.RequestException as exc:
        print(f"Erreur Telegram : {exc}")
        return False

def alert_message(item, current, reference, drop, saving):
    return (
        "🚨 PRICEGLITCH RADAR — PRIX ANORMALEMENT BAS ?\n"
        f"{item.get('name', 'Produit surveillé')}\n"
        f"Site : {urlparse(item['url']).netloc}\n"
        f"Prix détecté : {current:.2f} €\nPrix de référence : {reference:.2f} €\n"
        f"Écart : -{drop:.1f}% ({saving:.2f} €)\n"
        f"Détection : {datetime.now(timezone.utc).astimezone().strftime('%d/%m/%Y %H:%M:%S')}\n"
        f"Lien direct : {item['url']}\n"
        "⚠️ Prix à confirmer sur le site : erreur, promo, variante ou frais possibles. Vérifie le panier avant paiement."
    )

def scan():
    watchlist = read_json(WATCH_FILE, [])
    if not isinstance(watchlist, list):
        raise ValueError("priceglitch_watchlist.json doit contenir une liste JSON.")
    seen = read_json(SEEN_FILE, {})
    history = read_json(HISTORY_FILE, {})
    if not isinstance(seen, dict): seen = {}
    if not isinstance(history, dict): history = {}
    alerts = 0
    for item in watchlist:
        if not isinstance(item, dict) or not item.get("url"):
            print(f"Entrée ignorée (url manquante) : {item}")
            continue
        key = hashlib.sha256(item["url"].encode()).hexdigest()
        try:
            price = fetch_price(item["url"])
            reference = float(item.get("reference_price_eur") or 0)
            prior = history.get(key, [])
            if reference <= 0 and len(prior) >= 5:
                reference = sorted(prior)[int(len(prior) * 0.8)]
            history[key] = (prior + [price])[-60:]
            if reference <= price:
                print(f"{item.get('name', item['url'])}: {price:.2f} € (référence {reference:.2f} €, pas d'anomalie)")
                continue
            saving = reference - price
            drop = saving / reference * 100
            signature = f"{price:.2f}"
            if drop >= float(item.get("min_drop_percent", MIN_DROP_PERCENT)) and saving >= float(item.get("min_saving_eur", MIN_SAVING_EUR)) and seen.get(key) != signature:
                if telegram(alert_message(item, price, reference, drop, saving)):
                    seen[key] = signature
                    alerts += 1
                    print(f"ALERTE envoyée : {item.get('name')} {price:.2f} € (-{drop:.1f}%)")
                else:
                    print(f"ALERTE non envoyée (Telegram) : {item.get('name')}")
            else:
                print(f"{item.get('name', item['url'])}: {price:.2f} € — seuil non atteint ou déjà signalé")
        except (requests.RequestException, ValueError, TypeError) as exc:
            print(f"Échec lecture prix {item.get('url')}: {exc}")
    write_json(SEEN_FILE, seen)
    write_json(HISTORY_FILE, history)
    print(f"PriceGlitch Radar terminé. {len(watchlist)} URL(s), {alerts} alerte(s).")

if __name__ == "__main__":
    scan()
