import streamlit as st
import pandas as pd
import requests
import json
import os
from datetime import datetime
from pathlib import Path

DATA = Path("annonces.csv")
CONFIG = Path("config.json")

st.set_page_config(page_title="Vinted Sniper Électronique", page_icon="🎯", layout="wide")
st.title("🎯 Vinted Sniper — Électronique")
st.caption("Version web hébergeable. Analyse les annonces ajoutées/importées et envoie les alertes Telegram.")

DEFAULT_CONFIG = {"discount_alert_percent": 35, "min_profit_eur": 50}

def load_config():
    if CONFIG.exists():
        try:
            return {**DEFAULT_CONFIG, **json.loads(CONFIG.read_text(encoding="utf-8"))}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

def load_data():
    if DATA.exists():
        try:
            return pd.read_csv(DATA)
        except Exception:
            pass
    return pd.DataFrame(columns=["date_detectee","titre","marque","modele","prix_annonce","prix_marche","etat","lien","notes"])

def save_data(df):
    df.to_csv(DATA, index=False)

def telegram_credentials():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    try:
        token = st.secrets.get("TELEGRAM_BOT_TOKEN", token)
        chat_id = st.secrets.get("TELEGRAM_CHAT_ID", chat_id)
    except Exception:
        pass
    return token, chat_id

def send_telegram(message):
    token, chat_id = telegram_credentials()
    if not token or not chat_id:
        return False, "Telegram non configuré. Ajoute TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID dans les secrets de l'hébergement."
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = requests.post(url, data={"chat_id": chat_id, "text": message, "disable_web_page_preview": False}, timeout=15)
        r.raise_for_status()
        return True, "Alerte envoyée."
    except Exception as e:
        return False, f"Erreur Telegram : {e}"

def calc_discount(row):
    try:
        p, m = float(row["prix_annonce"]), float(row["prix_marche"])
        return ((m-p)/m*100) if m > 0 else 0
    except Exception:
        return 0

def alert_text(row, discount):
    return (
        f"🎯 BON PLAN POTENTIEL\n{row.get('titre','')}\n"
        f"Prix annonce : {row.get('prix_annonce','')} €\n"
        f"Valeur marché estimée : {row.get('prix_marche','')} €\n"
        f"Écart : {discount:.1f}%\nÉtat : {row.get('etat','à vérifier')}\n"
        f"Lien : {row.get('lien','')}\n"
        "Vérifier authenticité, état, accessoires et vendeur avant achat."
    )

cfg = load_config()
df = load_data()

with st.sidebar:
    st.header("Réglages alertes")
    cfg["discount_alert_percent"] = st.slider("Écart minimum au marché (%)", 10, 90, int(cfg["discount_alert_percent"]), 5)
    cfg["min_profit_eur"] = st.number_input("Économie potentielle minimum (€)", min_value=0, value=int(cfg["min_profit_eur"]), step=10)
    if st.button("Enregistrer les réglages"):
        save_config(cfg)
        st.success("Réglages enregistrés.")
    st.caption("Telegram se configure dans les secrets du service d'hébergement, pas dans cette page.")
    if st.button("Tester l'alerte Telegram"):
        ok, msg = send_telegram("🎯 Test Vinted Sniper : les alertes Telegram fonctionnent.")
        st.success(msg) if ok else st.error(msg)

tab1, tab2, tab3 = st.tabs(["📊 Tableau de bord", "➕ Ajouter une annonce", "📥 Import CSV"])

with tab1:
    if df.empty:
        st.info("Aucune annonce enregistrée. Ajoute une annonce ou importe un CSV pour démarrer.")
    else:
        df["ecart_pct"] = df.apply(calc_discount, axis=1)
        df["gain_estime"] = pd.to_numeric(df["prix_marche"], errors="coerce") - pd.to_numeric(df["prix_annonce"], errors="coerce")
        df["alerte"] = (df["ecart_pct"] >= cfg["discount_alert_percent"]) & (df["gain_estime"] >= cfg["min_profit_eur"])
        c1,c2,c3 = st.columns(3)
        c1.metric("Annonces suivies", len(df))
        c2.metric("Alertes potentielles", int(df["alerte"].sum()))
        c3.metric("Économie potentielle max", f"{df['gain_estime'].fillna(0).max():.0f} €")
        st.dataframe(df.sort_values("ecart_pct", ascending=False), use_container_width=True, hide_index=True)
        for _, row in df[df["alerte"]].iterrows():
            with st.expander(f"🚨 {row['titre']} — {row['prix_annonce']} € (écart {row['ecart_pct']:.1f}%)"):
                st.write(alert_text(row, row["ecart_pct"]))
                if st.button("Envoyer sur Telegram", key=f"tg_{row.name}"):
                    ok,msg = send_telegram(alert_text(row, row["ecart_pct"]))
                    st.success(msg) if ok else st.error(msg)
        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button("Télécharger les annonces CSV", csv, "annonces_vinted.csv", "text/csv")
        if st.button("Supprimer toutes les annonces"):
            DATA.unlink(missing_ok=True)
            st.rerun()

with tab2:
    with st.form("add"):
        titre = st.text_input("Titre de l'annonce")
        marque = st.selectbox("Marque", ["DJI","Dyson","Apple","Sony","Nintendo","GoPro","Samsung","Bose","Autre"])
        modele = st.text_input("Modèle exact")
        prix = st.number_input("Prix annoncé (€)", min_value=0.0, step=1.0)
        marche = st.number_input("Prix de marché estimé (€)", min_value=0.0, step=5.0)
        etat = st.selectbox("État", ["Neuf avec étiquette","Très bon état","Bon état","État satisfaisant","À réparer / incomplet","Non vérifié"])
        lien = st.text_input("Lien direct de l'annonce")
        notes = st.text_area("Notes / risques visibles")
        submitted = st.form_submit_button("Enregistrer et analyser")
    if submitted:
        new = {"date_detectee":datetime.now().isoformat(timespec="minutes"),"titre":titre,"marque":marque,"modele":modele,"prix_annonce":prix,"prix_marche":marche,"etat":etat,"lien":lien,"notes":notes}
        df = pd.concat([df, pd.DataFrame([new])], ignore_index=True)
        save_data(df)
        discount = calc_discount(new)
        st.success(f"Annonce enregistrée. Écart estimé : {discount:.1f}%")
        if discount >= cfg["discount_alert_percent"] and marche-prix >= cfg["min_profit_eur"]:
            ok,msg = send_telegram(alert_text(new, discount))
            st.info(msg)

with tab3:
    st.write("Import CSV : colonnes requises titre, prix_annonce, prix_marche, lien. Colonnes optionnelles date_detectee, marque, modele, etat, notes.")
    uploaded = st.file_uploader("Fichier CSV", type=["csv"])
    if uploaded:
        incoming = pd.read_csv(uploaded)
        for col in ["date_detectee","titre","marque","modele","prix_annonce","prix_marche","etat","lien","notes"]:
            if col not in incoming.columns:
                incoming[col] = ""
        if st.button("Importer les annonces"):
            df = pd.concat([df, incoming[["date_detectee","titre","marque","modele","prix_annonce","prix_marche","etat","lien","notes"]]], ignore_index=True)
            save_data(df)
            st.success(f"{len(incoming)} annonces importées.")
            st.rerun()

st.divider()
st.warning("Cette version hébergée ne collecte pas automatiquement les annonces Vinted. Elle analyse les annonces saisies/importées. Le fichier CSV peut ne pas persister après redémarrage de l'hébergement gratuit : télécharge régulièrement une sauvegarde.")
st.caption("La collecte automatique doit être raccordée à une source autorisée et compatible avec les conditions de Vinted.")
