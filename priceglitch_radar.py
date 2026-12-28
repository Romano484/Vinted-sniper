#!/usr/bin/env python3
"""PriceGlitch Radar: product-only price error and abnormal price detection."""
import json, os, re, hashlib
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
import requests
from bs4 import BeautifulSoup
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

WATCH=Path("priceglitch_watchlist.json")
SOURCES=Path("priceglitch_sources.json")
SEEN=Path("priceglitch_seen.json")
HISTORY=Path("priceglitch_history.json")
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip().replace("%0A","").replace("%0D","")
CHAT=os.getenv("TELEGRAM_CHAT_ID","").strip()
DROP=float(os.getenv("PRICEGLITCH_MIN_DROP_PERCENT","40"))
SAVE=float(os.getenv("PRICEGLITCH_MIN_SAVING_EUR","100"))
MAX_AGE_HOURS=float(os.getenv("PRICEGLITCH_MAX_AGE_HOURS","24"))
MAX_FEED_ALERTS=int(os.getenv("PRICEGLITCH_MAX_FEED_ALERTS_PER_RUN","2"))
MAX_FEED_ALERTS_PER_DAY=int(os.getenv("PRICEGLITCH_MAX_FEED_ALERTS_PER_DAY","5"))
HEAD={"User-Agent":"PriceGlitchRadar/1.1 (+deal feed scanner; contact not configured)","Accept-Language":"fr-FR,fr;q=0.9,en;q=0.7"}

def read(path,default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default
def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
def alert(msg, image_url=None):
    if not TOKEN or not CHAT: print("Telegram secrets missing");return False
    try:
        if image_url:
            try:
                image=requests.get(image_url,headers=HEAD,timeout=12)
                image.raise_for_status()
                if len(image.content)<=8_000_000 and image.headers.get("content-type","").startswith("image/"):
                    r=requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto",data={"chat_id":CHAT,"caption":msg[:1024]},files={"photo":("product.jpg",image.content,image.headers.get("content-type","image/jpeg"))},timeout=20)
                    r.raise_for_status();return True
            except requests.RequestException as e: print("Image Telegram indisponible, envoi texte:",e)
        r=requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",data={"chat_id":CHAT,"text":msg,"disable_web_page_preview":True},timeout=15)
        r.raise_for_status();return True
    except requests.RequestException as e: print("Telegram error:",e);return False

def entry_datetime(entry):
    for tag in ("pubDate","published","updated","{http://www.w3.org/2005/Atom}published","{http://www.w3.org/2005/Atom}updated"):
        raw=entry.findtext(tag)
        if not raw: continue
        try:
            dt=parsedate_to_datetime(raw)
            if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (TypeError,ValueError,OverflowError):
            try:
                dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
                if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (TypeError,ValueError): pass
    return None

def product_image_url(url):
    try:
        r=requests.get(url,headers=HEAD,timeout=12);r.raise_for_status()
        soup=BeautifulSoup(r.text,"html.parser")
        for attrs in ({"property":"og:image"},{"name":"twitter:image"},{"itemprop":"image"}):
            tag=soup.find("meta",attrs=attrs)
            if tag and tag.get("content","").startswith(("https://","http://")):
                return tag["content"]
        img=soup.find("img",src=True)
        if img and img["src"].startswith(("https://","http://")): return img["src"]
    except (requests.RequestException,ValueError) as e:
        print("Image produit introuvable:",url,e)
    return None
def parse_price(s):
    """Parse common French/European price strings without confusing decimals and thousands."""
    if s is None:
        return None
    text=str(s).replace("\u202f"," ").replace("\u00a0"," ").strip()
    match=re.search(r"(?<!\d)(?:\d{1,3}(?:[ .]\d{3})+|\d+)(?:[,.]\d{1,2})?",text)
    if not match:
        return None
    raw=match.group().strip()
    # Grouped thousands (1 299 or 1.299) are distinct from decimal comma/dot.
    if re.fullmatch(r"\d{1,3}(?:[ .]\d{3})+",raw):
        normalized=re.sub(r"[ .]","",raw)
    else:
        normalized=raw.replace(" ","").replace(",",".")
    try:
        value=float(normalized)
        return value if 1 <= value <= 100000 else None
    except ValueError:
        return None
def product_price(html):
    soup=BeautifulSoup(html,"html.parser")
    for node in soup.find_all("script",type="application/ld+json"):
        try: data=json.loads(node.string or node.get_text())
        except (ValueError,TypeError):continue
        stack=data if isinstance(data,list) else [data]
        while stack:
            obj=stack.pop()
            if isinstance(obj,dict):
                if isinstance(obj.get("@graph"),list):stack.extend(obj["@graph"])
                offers=obj.get("offers");offers=offers if isinstance(offers,list) else [offers]
                for o in offers:
                    if isinstance(o,dict) and o.get("priceCurrency","EUR")=="EUR":
                        p=parse_price(o.get("price") or o.get("lowPrice"))
                        if p:return p
                stack.extend(v for v in obj.values() if isinstance(v,(dict,list)))
            elif isinstance(obj,list):stack.extend(obj)
    for attrs in [{"property":"product:price:amount"},{"itemprop":"price"},{"name":"price"}]:
        tag=soup.find("meta",attrs=attrs)
        if tag:
            p=parse_price(tag.get("content") or tag.get("value"))
            if p:return p
    return None
def extract_price(html):
    return product_price(html)

def scan_watchlist(seen,hist):
    items=read(WATCH,[])
    if not isinstance(items,list):raise ValueError("watchlist doit être une liste JSON")
    for item in items:
        if not isinstance(item,dict) or not item.get("url"):continue
        key=hashlib.sha256(item["url"].encode()).hexdigest()
        try:
            r=requests.get(item["url"],headers=HEAD,timeout=18);r.raise_for_status()
            price=product_price(r.text)
            if price is None:print("Prix non exposé HTML:",item["url"]);continue
            ref=float(item.get("reference_price_eur") or 0)
            history=hist.get(key,[])
            if ref<=0 and len(history)>=5:ref=sorted(history)[int(len(history)*.8)]
            hist[key]=(history+[price])[-60:]
            if ref<=price:continue
            saving=ref-price;drop=saving/ref*100
            if drop>=float(item.get("min_drop_percent",DROP)) and saving>=float(item.get("min_saving_eur",SAVE)) and seen.get(key)!=f"{price:.2f}":
                msg=f"🚨 PRICEGLITCH RADAR — baisse inhabituelle ?\n{item.get('name','Produit')}\nPrix : {price:.2f} € | référence : {ref:.2f} €\n-{drop:.1f}% / économie {saving:.2f} €\n{item['url']}\nVérifie vendeur, variante, livraison et panier."
                if alert(msg):seen[key]=f"{price:.2f}"
        except Exception as e:print("Page produit échouée",item.get("url"),e)
def is_physical_product(title, description, link):
    """Reject generic deal posts, services, group orders and non-product announcements."""
    text=BeautifulSoup(f"{title} {description}", "html.parser").get_text(" ", strip=True).lower()
    blocked=re.compile(r"(bon de commande|commande group[eé]e|achat group[eé]|service|prestation|abonnement|assurance|formation|billet|voyage|location|coupon seul|code promo seul|recrutement|emploi|offre d'emploi|concours|collecte|donation|crowdfunding)")
    if blocked.search(text):
        return False
    # Require a recognizable product category or a product-like brand/model identifier.
    product_terms=re.compile(r"(smartphone|iphone|ipad|macbook|ordinateur|pc portable|tablette|t[eé]l[eé]viseur|tv oled|console|ps5|xbox|switch|casque|[eé]couteur|airpods|enceinte|audio|appareil photo|camera|drone|dji|dyson|aspirateur|robot|montre connect[eé]e|garmin|gpu|carte graphique|processeur|ssd|disque dur|ram|clavier|souris|imprimante|[eé]cran|monitor|projecteur|r[eé]frig[eé]rateur|lave linge|machine [aà] caf[eé]|cafeti[eè]re|lego|jouet|chaussure|veste|sac|outil|perceuse)")
    price= re.search(r"\d[\d .,]*\s?€", text)
    has_product=bool(product_terms.search(text))
    # Generic bargain headlines alone are not sufficient: product term + concrete price or product link.
    return has_product and (bool(price) or bool(link and urlparse(link).scheme in ("http","https")))

def clean_search_result_url(link):
    """Unwrap Bing News click-tracking links to the publisher's article URL."""
    try:
        parsed=urlparse(link or "")
        if parsed.netloc.endswith("bing.com") and parsed.path.endswith("/apiclick.aspx"):
            target=parse_qs(parsed.query).get("url",[])
            if target and target[0].startswith(("http://","https://")):
                return target[0]
    except (ValueError,TypeError):
        pass
    return link

def extract_prices(text):
    """Extract explicit euro prices from feed titles/descriptions."""
    return re.findall(r"\d[\d .,]*\s?€", str(text or ""))


def scan_feeds(seen):
    sources=read(SOURCES,[])
    if not isinstance(sources,list):
        raise ValueError("priceglitch_sources.json doit être une liste JSON")
    keywords=re.compile(r"(erreur de prix|prix erron[eé]|price error|price mistake|pricing error|prix cass[eé]|prix fou|prix aberrant|prix glitch|bug de prix|bug prix|erreur tarifaire|prix anormal|misprice|mispriced)",re.I)
    count=0; fresh=0; stale=0; unknown_date=0
    day_key="__feed_alerts_"+datetime.now(timezone.utc).strftime("%Y-%m-%d")
    daily_count=int(seen.get(day_key,0))
    for source in sources:
        try:
            r=requests.get(source["url"],headers=HEAD,timeout=20);r.raise_for_status()
            if "news.google.com/rss/search" in source["url"]:
                print("Recherche web RSS:",source.get("name","Google News"),"HTTP",r.status_code)
            root=ET.fromstring(r.content)
            entries=root.findall(".//item")
            entries+=root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for entry in entries[:100]:
                title=entry.findtext("title") or entry.findtext("{http://www.w3.org/2005/Atom}title") or ""
                link=entry.findtext("link") or ""
                if not link:
                    el=entry.find("{http://www.w3.org/2005/Atom}link")
                    if el is not None: link=el.attrib.get("href","")
                link=clean_search_result_url(link)
                desc=entry.findtext("description") or entry.findtext("{http://www.w3.org/2005/Atom}summary") or ""
                text=BeautifulSoup(title+" "+desc,"html.parser").get_text(" ",strip=True)
                published=entry_datetime(entry)
                if published is None:
                    unknown_date+=1
                    continue
                age_hours=(datetime.now(timezone.utc)-published).total_seconds()/3600
                if age_hours < -2 or age_hours > MAX_AGE_HOURS:
                    stale+=1
                    continue
                fresh+=1
                key=hashlib.sha256((source["url"]+"|"+link+"|"+title).encode()).hexdigest()
                if key in seen: continue
                # Product-only alerts: skip general deal posts and non-shopping content.
                if not is_physical_product(title,desc,link):
                    seen[key]=datetime.now(timezone.utc).isoformat()
                    continue
                if keywords.search(text):
                    prices=extract_prices(text)
                    if count>=MAX_FEED_ALERTS or daily_count>=MAX_FEED_ALERTS_PER_DAY:
                        print("Plafond alertes atteint, résultat conservé en seen:",title)
                        seen[key]=datetime.now(timezone.utc).isoformat()
                        continue
                    msg=f"🛰️ PRICEGLITCH RADAR — récent ({age_hours:.1f} h)\\nSource : {source.get('name',urlparse(source['url']).netloc)}\\n{title}\\nPrix mentionné : {', '.join(prices[:4]) if prices else 'à vérifier'}\\n{link}\\nAlerte candidate, pas une erreur confirmée : vérifie prix final, vendeur, variante et stock."
                    image_url=product_image_url(link)
                    if alert(msg,image_url):
                        seen[key]=datetime.now(timezone.utc).isoformat();count+=1;daily_count+=1;seen[day_key]=daily_count
                else:
                    seen[key]=datetime.now(timezone.utc).isoformat()
        except (requests.RequestException, ET.ParseError, KeyError, TypeError) as e:
            print("Flux inaccessible ou invalide",source.get("name","source"),e)
    print(f"Flux scan: {len(sources)} sources | {fresh} résultats récents | {stale} anciens exclus | {unknown_date} sans date exclus | {count} alertes (max {MAX_FEED_ALERTS}/scan, {MAX_FEED_ALERTS_PER_DAY}/jour).")
def main():
    seen=read(SEEN,{});hist=read(HISTORY,{})
    if not isinstance(seen,dict):seen={}
    if not isinstance(hist,dict):hist={}
    scan_feeds(seen)
    scan_watchlist(seen,hist)
    write(SEEN,seen);write(HISTORY,hist)
    print("PriceGlitch Radar terminé.")
if __name__=="__main__":main()
