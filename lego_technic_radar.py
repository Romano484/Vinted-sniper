#!/usr/bin/env python3
"""LEGO Technic Deal Radar: RSS discovery plus cautious direct Vinted search-page fetch."""
import json, os, re, hashlib, requests, xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse, parse_qs
from bs4 import BeautifulSoup

SOURCES=Path("lego_sources.json")
SEEN=Path("lego_seen.json")
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
CHAT=os.getenv("TELEGRAM_CHAT_ID","").strip()
MAX_AGE=float(os.getenv("LEGO_MAX_AGE_HOURS","24"))
MAX_PRICE=float(os.getenv("LEGO_MAX_LISTING_PRICE_EUR","120"))
MAX_RUN=int(os.getenv("LEGO_MAX_ALERTS_PER_RUN","2"))
MAX_DAY=int(os.getenv("LEGO_MAX_ALERTS_PER_DAY","5"))
HEAD={"User-Agent":"Mozilla/5.0 (compatible; LegoTechnicDealRadar/1.0)","Accept-Language":"fr-FR,fr;q=0.9"}

def read(path, default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default
def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
def date_of(entry):
    for tag in ("pubDate","published","updated","{http://www.w3.org/2005/Atom}published","{http://www.w3.org/2005/Atom}updated"):
        raw=entry.findtext(tag)
        if not raw:continue
        try:
            dt=parsedate_to_datetime(raw)
            if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (ValueError,TypeError,OverflowError):
            try:
                dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
                if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (ValueError,TypeError):pass
    return None
def clean_url(url):
    p=urlparse(url or "")
    if p.netloc.endswith("bing.com") and p.path.endswith("/apiclick.aspx"):
        u=parse_qs(p.query).get("url",[])
        if u and u[0].startswith(("http://","https://")):return u[0]
    return url
def price_from(text):
    text=str(text).replace("\u202f"," ").replace("\u00a0"," ")
    m=re.search(r"(?<!\d)(?:\d{1,3}(?:[ .]\d{3})+|\d+)(?:[,.]\d{1,2})?\s?(?:€|EUR)",text,re.I)
    if not m:return None
    raw=re.sub(r"\s*(?:€|EUR)$","",m.group(),flags=re.I).strip()
    if re.fullmatch(r"\d{1,3}(?:[ .]\d{3})+",raw):raw=re.sub(r"[ .]","",raw)
    else:raw=raw.replace(" ","").replace(",",".")
    try:
        n=float(raw);return n if 1<=n<=10000 else None
    except ValueError:return None
def vinted_search_urls():
    queries=["LEGO Technic 42115","LEGO Technic 42083","LEGO Technic 42143","LEGO Technic 42172","LEGO Technic 42100","LEGO Technic 42131","LEGO Technic 42146","LEGO Technic 42056","LEGO Technic 42177"]
    return [("Vinted public search: "+q,"https://www.vinted.fr/catalog?search_text="+requests.utils.quote(q)) for q in queries]
def parse_vinted_page(url):
    # Public pages only; no login, CAPTCHA bypass, proxy rotation or account actions.
    r=requests.get(url,headers=HEAD,timeout=18);r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser");items=[]
    for a in soup.select('a[href*="/items/"]'):
        href=a.get("href","");title=a.get_text(" ",strip=True)
        if not title or not href:continue
        parent=a
        for _ in range(3):
            if parent.parent:parent=parent.parent
        txt=parent.get_text(" ",strip=True)
        full="https://www.vinted.fr"+href if href.startswith("/") else href
        if full.startswith("https://www.vinted.fr/items/"):items.append((title,txt,full))
    return list({x[2]:x for x in items}.values())
def image_of(url):
    try:
        r=requests.get(url,headers=HEAD,timeout=10);r.raise_for_status()
        soup=BeautifulSoup(r.text,"html.parser")
        for a in ({"property":"og:image"},{"name":"twitter:image"}):
            m=soup.find("meta",attrs=a)
            if m and m.get("content","").startswith("http"):return m["content"]
    except requests.RequestException as e:print("Image skip",e)
    return None
def send(text,image_url=None):
    if not TOKEN or not CHAT:print("Telegram secrets absent");return False
    try:
        if image_url:
            try:
                r=requests.get(image_url,headers=HEAD,timeout=10);r.raise_for_status()
                if r.headers.get("content-type","").startswith("image/") and len(r.content)<8_000_000:
                    t=requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto",data={"chat_id":CHAT,"caption":text[:1024]},files={"photo":("lego.jpg",r.content,r.headers.get("content-type","image/jpeg"))},timeout=20)
                    t.raise_for_status();return True
            except requests.RequestException as e:print("Image fallback",e)
        r=requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",data={"chat_id":CHAT,"text":text,"disable_web_page_preview":True},timeout=15);r.raise_for_status();return True
    except requests.RequestException as e:print("Telegram error",e);return False
def main():
    sources=read(SOURCES,[])
    if not isinstance(sources,list):raise ValueError("lego_sources.json must be a list")
    seen=read(SEEN,{})
    if not isinstance(seen,dict):seen={}
    day=datetime.now(timezone.utc).strftime("%Y-%m-%d");dk="__alerts_"+day;daily=int(seen.get(dk,0));sent=0;fresh=0;vinted_pages=0;vinted_items=0;vinted_errors=0
    SETS={
        "42115":("Lamborghini Sián FKP 37",3696,370),
        "42083":("Bugatti Chiron",3599,370),
        "42143":("Ferrari Daytona SP3",3778,450),
        "42172":("McLaren P1",3893,450),
        "42056":("Porsche 911 GT3 RS",2704,300),
        "42100":("Liebherr R 9800",4108,450),
        "42131":("Cat D11 Bulldozer",3854,450),
        "42146":("Liebherr LR 11000",2883,680),
        "42110":("Land Rover Defender",2573,200),
        "42177":("Mercedes-Benz G 500",2891,250),
    }
    set_pattern=re.compile(r"\\b("+ "|".join(SETS) + r")\\b",re.I)
    MIN_PIECES=int(os.getenv("LEGO_MIN_PIECES","2500"))
    MIN_GAP=float(os.getenv("LEGO_MIN_GROSS_GAP_EUR","150"))
    block=re.compile(r"(compatible|compatible avec lego|inspir[eé] de|notice seule|bo[iî]te vide|pi[eè]ces seules|non officiel|clone|fake|contrefa[cç]on|reproduction)",re.I)
    # Attempt direct public Vinted search pages; if blocked, RSS scanning continues.
    for source_name,search_url in vinted_search_urls():
        try:
            page_items=parse_vinted_page(search_url)
            vinted_pages+=1
            vinted_items+=len(page_items)
            print(f"VINTED OK: {source_name} — HTTP page parsed, {len(page_items)} listing links")
            for title,txt,link in page_items[:40]:
                key=hashlib.sha256((link+"|"+title).encode()).hexdigest()
                if key in seen:continue
                match=set_pattern.search(txt+" "+title)
                if not match or block.search(txt+" "+title):
                    seen[key]=datetime.now(timezone.utc).isoformat();continue
                code=match.group(1);set_name,pieces,reference=SETS[code]
                if pieces<MIN_PIECES:seen[key]=datetime.now(timezone.utc).isoformat();continue
                price=price_from(txt+" "+title);gap=reference-price if price is not None else -1
                if price is None or price>MAX_PRICE or gap<MIN_GAP:
                    seen[key]=datetime.now(timezone.utc).isoformat();continue
                if sent>=MAX_RUN or daily>=MAX_DAY:continue
                msg=f"💎 LEGO TECHNIC VINTED — {code}\\n{set_name} | {pieces:,} pièces\\nPrix annonce : {price:.2f} €\\nRéférence neuf historique : ~{reference:.0f} €\\nÉcart brut estimé : {gap:.0f} €\\n{title}\\n{link}\\n\\nÉcart brut, pas marge garantie. Vérifie état, complétude, authenticité et frais."
                if send(msg,image_of(link)):
                    seen[key]=datetime.now(timezone.utc).isoformat();sent+=1;daily+=1;seen[dk]=daily
        except (requests.RequestException,KeyError,TypeError) as e:
            vinted_errors+=1
            print(f"VINTED ERROR: {source_name}: {type(e).__name__}: {str(e)[:250]}")
    for src in sources:
        try:
            r=requests.get(src["url"],headers=HEAD,timeout=18);r.raise_for_status();root=ET.fromstring(r.content)
            entries=root.findall(".//item")+root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for e in entries[:60]:
                title=e.findtext("title") or e.findtext("{http://www.w3.org/2005/Atom}title") or ""
                link=e.findtext("link") or ""
                if not link:
                    x=e.find("{http://www.w3.org/2005/Atom}link")
                    if x is not None:link=x.attrib.get("href","")
                link=clean_url(link)
                desc=e.findtext("description") or e.findtext("{http://www.w3.org/2005/Atom}summary") or ""
                txt=BeautifulSoup(title+" "+desc,"html.parser").get_text(" ",strip=True)
                dt=date_of(e)
                if not dt or (datetime.now(timezone.utc)-dt).total_seconds()>MAX_AGE*3600:continue
                fresh+=1
                key=hashlib.sha256((link+"|"+title).encode()).hexdigest()
                if key in seen:continue
                match=set_pattern.search(txt)
                if not match or block.search(txt):
                    seen[key]=datetime.now(timezone.utc).isoformat();continue
                code=match.group(1)
                set_name,pieces,reference=SETS[code]
                if pieces<MIN_PIECES:
                    seen[key]=datetime.now(timezone.utc).isoformat();continue
                price=price_from(txt)
                gap=reference-price if price is not None else -1
                if price is None or price>MAX_PRICE or gap<MIN_GAP:
                    seen[key]=datetime.now(timezone.utc).isoformat();continue
                if sent>=MAX_RUN or daily>=MAX_DAY:
                    print("Quota reached; listing marked seen",title);seen[key]=datetime.now(timezone.utc).isoformat();continue
                age=(datetime.now(timezone.utc)-dt).total_seconds()/3600
                msg=f"💎 LEGO TECHNIC GROS SET — {code}\n{set_name} | {pieces:,} pièces\nPrix annonce : {price:.2f} €\nRéférence neuf historique : ~{reference:.0f} €\nÉcart brut estimé : {gap:.0f} € (seuil {MIN_GAP:.0f} €)\nAnnonce récente : {age:.1f} h\n{title}\nSource : {src.get('name','RSS')}\n{link}\n\nÉcart au prix neuf, pas une marge de revente garantie. Vérifie authenticité, complétude, ventes conclues, frais et livraison."
                if send(msg,image_of(link)):
                    seen[key]=datetime.now(timezone.utc).isoformat();sent+=1;daily+=1;seen[dk]=daily
        except (requests.RequestException,ET.ParseError,KeyError,TypeError) as e:print("Feed error",src.get("name","source"),e)
    write(SEEN,seen);print(f"LEGO radar terminé: {len(sources)} flux RSS, {fresh} résultats RSS récents, {vinted_pages} pages Vinted récupérées, {vinted_items} annonces extraites, {vinted_errors} erreurs Vinted, {sent} alertes.")
if __name__=="__main__":main()
