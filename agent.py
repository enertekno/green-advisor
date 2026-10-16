import os
import re
import time
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
from urllib.parse import quote
import google.generativeai as genai
from datetime import datetime, timedelta

# -------------------------------------------------------------
# CONFIGURAZIONE BOT, CANALI E WHATSAPP
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
WHATSAPP_NUMERO = "393517591236"  # Numero senza '+' per il link diretto wa.me

CANALI = {
    "PMI": "-1004401878723",            # Enertekno - Imprese & PMI
    "INSTALLATORI": "-1004405148343",   # Enertekno - Installatori Tech
    "PROFESSIONISTI": "-1004334924733", # Enertekno - Professionisti & Consulenti
    "ENTI": "-1004352243891"            # Enertekno - Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
NOME_MODELLO_ATTIVO = None

# Parole chiave per il pre-filtro locale (risparmia chiamate API e quota Free)
PAROLE_CHIAVE_ENERGY = [
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "comunità energet", "cer", "5.0", "decarbonizz", "clima", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica"
]

# -------------------------------------------------------------
# ARCHIVIO STORICO (SQLite)
# -------------------------------------------------------------
def init_db():
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS elementi_notificati (
            id TEXT PRIMARY KEY,
            data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def elemento_gia_notificato(identificativo):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("SELECT id FROM elementi_notificati WHERE id = ?", (identificativo,))
    trovato = c.fetchone() is not None
    conn.close()
    return trovato

def registra_elemento(identificativo):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO elementi_notificati (id) VALUES (?)", (identificativo,))
    conn.commit()
    conn.close()

# -------------------------------------------------------------
# TRASMISSIONE TELEGRAM CON PULSANTI INTERATTIVI
# -------------------------------------------------------------
def invia_telegram(chat_id, testo, reply_markup=None):
    token = str(TELEGRAM_BOT_TOKEN).strip()
    url_api = f"https://api.telegram.org/bot{token}/sendMessage"
    url_api = re.sub(r'\[.*?\]\((.*?)\)', r'\1', url_api).replace("[", "").replace("]", "")

    payload = {
        "chat_id": chat_id,
        "text": testo,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        r = requests.post(url_api, json=payload, timeout=15)
        if r.status_code != 200:
            payload.pop("parse_mode", None)
            r2 = requests.post(url_api, json=payload, timeout=15)
            print(f"  [Telegram] Fallback a testo su {chat_id} (Status: {r2.status_code})")
        else:
            print(f"  [Telegram OK] Consegnato a {chat_id}")
    except Exception as e:
        print(f"  [Telegram ERRORE] {e}")

# -------------------------------------------------------------
# SELEZIONE DINAMICA MODELLO GEMINI
# -------------------------------------------------------------
def ottieni_modello_funzionante():
    global NOME_MODELLO_ATTIVO
    if NOME_MODELLO_ATTIVO:
        return NOME_MODELLO_ATTIVO

    preferiti = [
        "gemini-2.0-flash",
        "gemini-2.5-flash",
        "gemini-1.5-flash",
        "gemini-1.5-pro"
    ]

    try:
        modelli_raw = list(genai.list_models())
        disponibili = [
            m.name.replace("models/", "")
            for m in modelli_raw
            if "generateContent" in getattr(m, "supported_generation_methods", [])
        ]
        for p in preferiti:
            if p in disponibili:
                NOME_MODELLO_ATTIVO = p
                print(f"Modello selezionato: {NOME_MODELLO_ATTIVO}")
                return NOME_MODELLO_ATTIVO

        if disponibili:
            NOME_MODELLO_ATTIVO = disponibili[0]
            return NOME_MODELLO_ATTIVO
    except Exception:
        pass

    NOME_MODELLO_ATTIVO = "gemini-2.0-flash"
    return NOME_MODELLO_ATTIVO

# -------------------------------------------------------------
# PRE-FILTRO LOCALE
# -------------------------------------------------------------
def ha_attinenza_energetica(titolo, testo):
    contenuto = (titolo + " " + testo).lower()
    return any(parola in contenuto for parola in PAROLE_CHIAVE_ENERGY)

# -------------------------------------------------------------
# RACCOLTA FONTI
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita = []
    
    feed_rss = [
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"},
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea"}
    ]

    for feed in feed_rss:
        try:
            dati = feedparser.parse(feed['url'])
            for voce in dati.entries[:5]:
                if hasattr(voce, 'link'):
                    novita.append({
                        "id": voce.link,
                        "titolo": getattr(voce, 'title', 'Aggiornamento'),
                        "link": voce.link,
                        "fonte": feed['fonte']
                    })
        except Exception:
            pass

    siti_web = [
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi Operativi"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi"},
        {"url": "https://www.mit.gov.it/comunicazione/news", "fonte": "MIT - News"},
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Bandi"},
        {"url": "https://bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Bandi"},
        {"url": "https://bandi.regione.piemonte.it/contributi-finanziamenti", "fonte": "Regione Piemonte - Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Opportunità"}
    ]

    for sito in siti_web:
        try:
            r = requests.get(sito['url'], headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}, timeout=10)
            soup = BeautifulSoup(r.text, 'html.parser')
            trovati = 0
            for a in soup.find_all('a', href=True):
                href = a['href']
                testo = a.get_text(strip=True)
                if len(testo) > 20 and any(k in href.lower() for k in ['bando', 'news', 'avviso', 'contribut', 'transizione']):
                    if href.startswith('/'):
                        from urllib.parse import urljoin
                        href = urljoin(sito['url'], href)
                    novita.append({
                        "id": href,
                        "titolo": testo,
                        "link": href,
                        "fonte": sito['fonte']
                    })
                    trovati += 1
                    if trovati >= 3:
                        break
        except Exception:
            pass

    return novita

def analizza_pagina(url):
    try:
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}, timeout=10)
        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for a in soup.find_all('a', href=True):
            href = a['href']
            label = a.get_text(strip=True)
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'guida']):
                if href.startswith('/'):
                    from urllib.parse import urljoin
                    href = urljoin(url, href)
                allegati.append({"nome": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo = " ".join(soup.stripped_strings)
        return testo[:10000], allegati[:4]
    except Exception:
        return "", []

# -------------------------------------------------------------
# VALUTAZIONE AI CON GENERAZIONE HASHTAG E PAUSA ANTI-429
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei il Direttore Tecnico e Finanziario di Enertekno.
    Fonte: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    Istruzioni:
    Valuta se riguarda: efficienza energetica, FER, Transizione 5.0, crediti d'imposta, CER o bandi ambientali.
    Se NON pertinente, rispondi: {{"pertinente": false}}

    Se PERTINENTE, compila solo i target realmente interessati (tra PMI, INSTALLATORI, PROFESSIONISTI, ENTI) e aggiungi 3 hashtag pertinenti (es: "#Transizione50 #Fotovoltaico #FondoPerduto"):
    {{
      "pertinente": true,
      "rating": 4,
      "hashtag": "#Transizione50 #Fotovoltaico #FondoPerduto",
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara",
          "ente": "Ente",
          "agevolazione_liquidita": "Entità contributo/credito",
          "requisiti_accesso": "Soggetti ammessi",
          "scadenza": "Scadenza",
          "azione_immediata": "Azione consigliata"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo",
          "ente": "Ente",
          "tecnologie_impianti": "Tecnologie ammesse",
          "stato_piattaforma": "Iter/Portale",
          "leva_commerciale": "Argomento di vendita",
          "scadenza": "Scadenza"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo normativo",
          "ente": "Autorità",
          "norma_riferimento": "Articolo/Decreto",
          "asseverazioni_dnsh": "Parametri e perizie",
          "cumulabilita": "Cumulabilità",
          "scadenza": "Termini"
        }},
        "ENTI": {{
          "titolo": "Titolo per la PA",
          "ente": "Ente",
          "dotazione_copertura": "Fondo stanziato",
          "spese_ammissibili": "Interventi ammessi",
          "ruolo_rup": "Indicazioni per il RUP",
          "scadenza": "Scadenza"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome file", "url": "https://..."}}]
    }}
    """

    for tentativo in range(3):
        try:
            modello_nome = ottieni_modello_funzionante()
            model = genai.GenerativeModel(modello_nome)
            res = model.generate_content(prompt)
            raw_text = res.text.strip()
            
            if raw_text.startswith("```json"):
                raw_text = raw_text[7:]
            if raw_text.startswith("```"):
                raw_text = raw_text[3:]
            if raw_text.endswith("```"):
                raw_text = raw_text[:-3]
            
            # Pausa prudenziale di 13s per rispettare i limiti Free di 5 req/min
            time.sleep(13)
            return json.loads(raw_text.strip())

        except Exception as e:
            err_str = str(e)
            if "429" in err_str or "quota" in err_str.lower():
                print(f"    [Attesa Quota 429] Pausa 35s prima di riprovare ({tentativo+1}/3)...")
                time.sleep(35)
            else:
                print(f"    [Errore Gemini] {e}")
                break

    return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH TELEGRAM CON PULSANTI WHATSAPP & WEB
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    rating = dati.get("rating", 3)
    stelle = "⭐" * max(1, min(5, int(rating)))
    hashtag = dati.get("hashtag", "#TransizioneEcologica #Enertekno")
    allegati = dati.get("documenti_utili", [])

    allegati_str = ""
    if allegati:
        allegati_str = "\n📎 *Documenti allegati:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n" for doc in allegati
        )

    # 1. CANALE PMI
    if "PMI" in schede and CANALI.get("PMI"):
        s = schede["PMI"]
        msg = (
            f"💼 *OPPORTUNITÀ INCENTIVI PER PMI*\n"
            f"Valutazione Enertekno: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Ente:* {s.get('ente')} ({fonte_originale})\n"
            f"💰 *Agevolazione:* {s.get('agevolazione_liquidita')}\n"
            f"🏢 *Chi può accedere:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Tempistiche:* {s.get('scadenza')}\n\n"
            f"🎯 *Cosa fare subito:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, vorrei richiedere un pre-screening per la mia azienda sul bando: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening su WhatsApp", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Scheda Ufficiale & Fonte", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI"], msg, reply_markup=tastiera)

    # 2. CANALE INSTALLATORI
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        msg = (
            f"🔧 *RADAR TECNICO & CANTIERI*\n"
            f"Opportunità commerciale: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Ente:* {s.get('ente')} ({fonte_originale})\n"
            f"⚙️ *Tecnologie ammesse:* {s.get('tecnologie_impianti')}\n"
            f"🖥 *Stato Portale:* {s.get('stato_piattaforma')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"💼 *Leva per chiudere contratti:*\n{s.get('leva_commerciale')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, ho pratiche/clienti interessati a: {s.get('titolo')}. Vorrei supporto tecnico.")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Supporto Pratiche su WhatsApp", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Scheda Tecnica Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["INSTALLATORI"], msg, reply_markup=tastiera)

    # 3. CANALE PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg = (
            f"📐 *ANALISI NORMATIVA & ASSEVERAZIONI*\n"
            f"Rilevanza tecnica: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità:* {s.get('ente')} ({fonte_originale})\n"
            f"⚖️ *Quadro normativo:* {s.get('norma_riferimento')}\n"
            f"📑 *Parametri tecnici & DNSH:* {s.get('asseverazioni_dnsh')}\n"
            f"🔄 *Cumulabilità:* {s.get('cumulabilita')}\n"
            f"⏳ *Termini:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, vorrei approfondire la conformità e diagnosi energetica per: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Collabora con Enertekno su WhatsApp", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Testo Normativo Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PROFESSIONISTI"], msg, reply_markup=tastiera)

    # 4. CANALE ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        msg = (
            f"🏛 *FONDI & TRANSIZIONE PER LA PA*\n"
            f"Indice priorità: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Istituzione:* {s.get('ente')} ({fonte_originale})\n"
            f"💶 *Copertura finanziaria:* {s.get('dotazione_copertura')}\n"
            f"📋 *Interventi ammissibili:* {s.get('spese_ammissibili')}\n"
            f"⏱ *Indicazioni operative RUP:*\n{s.get('ruolo_rup')}\n"
            f"⏳ *Scadenza candidature:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, siamo un Ente locale e vorremmo assistenza tecnica RUP per il bando: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Assistenza RUP su WhatsApp", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Bando e Modulistica", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["ENTI"], msg, reply_markup=tastiera)

# -------------------------------------------------------------
# AVVIO OPERATIVO
# -------------------------------------------------------------
def avvia_agente():
    print("=== AVVIO MONITORAGGIO ENERTEKNO ===")
    
    # Reset della memoria per mostrare subito le nuove schede con pulsanti
    if os.path.exists("storico.db"):
        os.remove("storico.db")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente.")
        return

    genai.configure(api_key=GEMINI_API_KEY)
    init_db()

    voci = estrai_novita_fonti()
    print(f"Scansione completata: trovati {len(voci)} elementi complessivi.")

    conteggio_inviati = 0
    for idx, voce in enumerate(voci, start=1):
        id_elemento = voce["id"]
        
        if elemento_gia_notificato(id_elemento):
            continue

        print(f"\n[{idx}/{len(voci)}] Fonte: {voce['fonte']} | Titolo: {voce['titolo'][:45]}...")
        testo, allegati = analizza_pagina(voce["link"])
        
        if len(testo) < 80:
            print("  -> Testo non sufficiente, saltato.")
            registra_elemento(id_elemento)
            continue

        # Pre-filtro a costo zero
        if not ha_attinenza_energetica(voce["titolo"], testo):
            print("  -> Escluso dal pre-filtro (non attinente a energia/PMI).")
            registra_elemento(id_elemento)
            continue

        print("  -> ✅ Notizia attinente: analisi verticale con Gemini...")
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Inoltro con pulsanti per i target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati += 1
        
        registra_elemento(id_elemento)

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
