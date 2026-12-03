import os
import json
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
import feedparser
import requests
from google import genai

# ==========================================
# CONFIGURAZIONE VARIABILI D'AMBIENTE
# ==========================================
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

LINKEDIN_ACCESS_TOKEN = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").strip()
LINKEDIN_PERSON_URN = os.environ.get("LINKEDIN_PERSON_URN", "").strip()

FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_PAGE_ACCESS_TOKEN = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()

STORICO_FILE = "storico.json"
WHATSAPP_LINK = "https://wa.me/393470000000?text=Buongiorno%2C%20vorrei%20una%20valutazione%20tecnica%20da%20EnerTekno"

# Feed RSS di settore (Energia, Bandi, Normativa)
RSS_FEEDS = [
    "https://www.qualenergia.it/feed/",
    "https://www.rinnovabili.it/feed/",
    "https://www.gse.it/media/comunicati/rss",
    "https://www.mase.gov.it/notizie/rss.xml",
    "https://www.efficienzaenergetica.enea.it/component/obrss/news.feed"
]

KEYWORDS = [
    "conto termico", "transizione 5.0", "5.0", "gse", "enea", "incentivi",
    "efficienza energetica", "fotovoltaico", "pompe di calore", "diagnosi energetica",
    "cer", "comunità energetiche", "ambiente", "rifiuti", "autorizzazioni", "aua",
    "aia", "esg", "sostenibilità", "bandi", "pnrr", "decarbonizzazione"
]

# ==========================================
# GESTIONE STORICO E LIMITI SETTIMANALI
# ==========================================
def carica_storico():
    if os.path.exists(STORICO_FILE):
        try:
            with open(STORICO_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return {"pubblicati": data, "linkedin_log": []}
                return data
        except Exception as e:
            print(f"[WARN] Errore lettura storico: {e}")
    return {"pubblicati": [], "linkedin_log": []}


def salva_storico(storico):
    storico["pubblicati"] = storico["pubblicati"][-300:]
    storico["linkedin_log"] = storico["linkedin_log"][-50:]
    with open(STORICO_FILE, "w", encoding="utf-8") as f:
        json.dump(storico, f, ensure_ascii=False, indent=2)


def puo_pubblicare_su_linkedin(storico):
    ora = datetime.now(timezone.utc)
    sette_giorni_fa = ora - timedelta(days=7)
    post_recenti = []
    for ts in storico.get("linkedin_log", []):
        try:
            dt = datetime.fromisoformat(ts)
            if dt > sette_giorni_fa:
                post_recenti.append(ts)
        except Exception:
            continue
    storico["linkedin_log"] = post_recenti
    return len(post_recenti) < 3


# ==========================================
# GENERAZIONE TESTI CON GEMINI
# ==========================================
def genera_contenuti_social(titolo, sommario, link):
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY mancante.")

    client = genai.Client(api_key=GEMINI_API_KEY)

    prompt = f"""
Sei il consulente senior di EnerTekno (società specializzata in efficienza energetica, Conto Termico, Transizione 5.0, impianti fotovoltaici, pompe di calore e incentivi per imprese).
Analizza questa notizia di settore e genera 3 testi distinti esclusivamente a nome di EnerTekno in formato JSON puro (senza markdown ```json):

NOTIZIA:
Titolo: {titolo}
Sintesi: {sommario}
Link fonte: {link}

REGOLE RIGIDE PER I 3 CAMPI JSON:
1. "telegram":
   - Tono tecnico, chiaro e concreto per imprenditori e professionisti.
   - Usa formattazione HTML semplice (<b>, <i>).
   - Spiega in 4-5 righe cosa cambia e qual è l'opportunità pratica per le aziende.
   - Chiudi con:
     🔗 <a href="{link}">Approfondisci la fonte</a>
     💬 Vuoi verificare l'impatto sulla tua azienda? <a href="{WHATSAPP_LINK}">Scrivici su WhatsApp per una valutazione tecnica con EnerTekno</a>

2. "linkedin_post":
   - Post B2B autorevole firmato EnerTekno di massimo 1.100 caratteri.
   - NON INSERIRE ALCUN LINK (né http, né https, né www) nel testo del post.
   - Inizia con un gancio forte sul problema/opportunità per le PMI o aziende energivore.
   - Spiega l'impatto pratico della novità con elenchi puntati puliti.
   - Chiudi con una domanda aperta per stimolare i commenti e la frase: "Trovi il link alla fonte ufficiale nel primo commento 👇" seguito da 3-4 hashtag pertinenti (#EnerTekno #EfficienzaEnergetica #ContoTermico #Transizione50).

3. "facebook_post":
   - Post divulgativo ma professionale per la Pagina aziendale EnerTekno (max 900 caratteri).
   - Spiega il vantaggio concreto per aziende e privati interessati.
   - Chiudi con una call to action conversazionale ("Scrivici nei commenti o su WhatsApp per una prima valutazione tecnica con i consulenti EnerTekno") e inserisci su nuova riga:
     Fonte ufficiale: {link}

Restituisci SOLO un oggetto JSON valido con le chiavi: "telegram", "linkedin_post", "facebook_post".
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )

    testo_pulito = response.text.strip()
    if testo_pulito.startswith("```"):
        testo_pulito = testo_pulito.strip("`")
        if testo_pulito.startswith("json"):
            testo_pulito = testo_pulito[4:].strip()

    return json.loads(testo_pulito)


# ==========================================
# PUBBLICAZIONE TELEGRAM
# ==========================================
def invia_telegram(testo):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("[SKIP] Credenziali Telegram non configurate.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": testo,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    resp = requests.post(url, json=payload, timeout=20)
    if resp.status_code == 200:
        print("[OK] Pubblicato su Telegram.")
        return True
    print(f"[ERRORE] Telegram ({resp.status_code}): {resp.text}")
    return False


# ==========================================
# PUBBLICAZIONE LINKEDIN (AUTO-URN + ZERO-LINK)
# ==========================================
def ottieni_linkedin_urn(headers):
    if LINKEDIN_PERSON_URN:
        return LINKEDIN_PERSON_URN
    resp = requests.get("https://api.linkedin.com/v2/userinfo", headers=headers, timeout=15)
    if resp.status_code == 200:
        sub = resp.json().get("sub")
        if sub:
            urn = f"urn:li:person:{sub}"
            print(f"[INFO] URN LinkedIn ricavato automaticamente: {urn}")
            return urn
    print(f"[ERRORE] Impossibile ricavare URN LinkedIn ({resp.status_code}): {resp.text}")
    return None


def pubblica_linkedin(testo_post, link_fonte):
    if not LINKEDIN_ACCESS_TOKEN:
        print("[SKIP] LINKEDIN_ACCESS_TOKEN non configurato.")
        return False

    headers = {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }

    person_urn = ottieni_linkedin_urn(headers)
    if not person_urn:
        return False

    post_url = "https://api.linkedin.com/v2/ugcPosts"
    post_payload = {
        "author": person_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": testo_post},
                "shareMediaCategory": "NONE"
            }
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
        }
    }

    resp = requests.post(post_url, headers=headers, json=post_payload, timeout=20)
    if resp.status_code not in (200, 201):
        print(f"[ERRORE] LinkedIn Post ({resp.status_code}): {resp.text}")
        return False

    post_urn = resp.headers.get("x-restli-id") or resp.json().get("id")
    print(f"[OK] Post pubblicato su LinkedIn (URN: {post_urn}).")

    if post_urn and link_fonte:
        time.sleep(3)
        encoded_urn = urllib.parse.quote(post_urn, safe="")
        comment_url = f"https://api.linkedin.com/v2/socialActions/{encoded_urn}/comments"
        comment_payload = {
            "actor": person_urn,
            "message": {
                "text": f"🔗 Approfondisci la notizia ufficiale qui: {link_fonte}\n\nPer una valutazione tecnica dedicata con EnerTekno: {WHATSAPP_LINK}"
            }
        }
        c_resp = requests.post(comment_url, headers=headers, json=comment_payload, timeout=20)
        if c_resp.status_code in (200, 201):
            print("[OK] Primo commento con link aggiunto su LinkedIn.")
        else:
            print(f"[WARN] Impossibile aggiungere primo commento LinkedIn ({c_resp.status_code}): {c_resp.text}")

    return True


# ==========================================
# PUBBLICAZIONE PAGINA FACEBOOK
# ==========================================
def pubblica_facebook(testo_post, link_fonte):
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN:
        print("[SKIP] Credenziali Facebook non configurate (FB_PAGE_ID o FB_PAGE_ACCESS_TOKEN mancanti).")
        return False

    url = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}/feed"
    payload = {
        "message": testo_post,
        "link": link_fonte,
        "access_token": FB_PAGE_ACCESS_TOKEN
    }

    resp = requests.post(url, data=payload, timeout=20)
    if resp.status_code == 200:
        post_id = resp.json().get("id")
        print(f"[OK] Pubblicato sulla Pagina Facebook EnerTekno (Post ID: {post_id}).")
        return True

    print(f"[ERRORE] Facebook ({resp.status_code}): {resp.text}")
    return False


# ==========================================
# RICERCA NOTIZIA E ORCHESTRAZIONE
# ==========================================
def trova_notizia_rilevante(storico):
    pubblicati = set(storico.get("pubblicati", []))

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:8]:
                link = entry.get("link", "").strip()
                titolo = entry.get("title", "").strip()
                sommario = entry.get("summary", entry.get("description", "")).strip()

                if not link or link in pubblicati:
                    continue

                testo_ricerca = f"{titolo} {sommario}".lower()
                if any(kw in testo_ricerca for kw in KEYWORDS):
                    return {"titolo": titolo, "sommario": sommario, "link": link}
        except Exception as e:
            print(f"[WARN] Errore lettura feed {feed_url}: {e}")

    return None


def main():
    print("=== Avvio Agente EnerTekno ===")
    storico = carica_storico()

    notizia = trova_notizia_rilevante(storico)
    if not notizia:
        print("[INFO] Nessuna nuova notizia rilevante trovata in questa esecuzione.")
        return

    print(f"[INFO] Notizia selezionata: {notizia['titolo']}")

    try:
        contenuti = genera_contenuti_social(
            notizia["titolo"],
            notizia["sommario"],
            notizia["link"]
        )
    except Exception as e:
        print(f"[ERRORE] Generazione testi Gemini fallita: {e}")
        return

    # 1. Telegram
    ok_tg = invia_telegram(contenuti.get("telegram", ""))

    # 2. LinkedIn (rispetta il limite max 3 post/settimana)
    ok_li = False
    if puo_pubblicare_su_linkedin(storico):
        ok_li = pubblica_linkedin(contenuti.get("linkedin_post", ""), notizia["link"])
        if ok_li:
            storico["linkedin_log"].append(datetime.now(timezone.utc).isoformat())
    else:
        print("[INFO] Limite settimanale LinkedIn (3 post/7 giorni) raggiunto. Salto LinkedIn.")

    # 3. Facebook
    ok_fb = pubblica_facebook(contenuti.get("facebook_post", ""), notizia["link"])

    # Registra la notizia come pubblicata se almeno un canale è andato a buon fine
    if ok_tg or ok_li or ok_fb:
        storico["pubblicati"].append(notizia["link"])
        salva_storico(storico)
        print("=== Ciclo completato e storico aggiornato ===")
    else:
        print("[WARN] Nessuna pubblicazione riuscita, storico non aggiornato.")


if __name__ == "__main__":
    main()
