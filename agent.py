import os
import re
import time
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
from urllib.parse import quote
from google import genai
from google.genai import types
from datetime import datetime, timedelta

# -------------------------------------------------------------
# CONFIGURAZIONE CANALI E WHATSAPP
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
WHATSAPP_NUMERO = "393517591236"

CANALI = {
    "PMI_ENERTEKNO": "-1004401878723",          # Canale diretto Enertekno PMI
    "OBIETTIVO_AMBIENTE": "-1004296691972",     # Sportello Energia Obiettivo Ambiente
    "INSTALLATORI": "-1004405148343",           # Enertekno Installatori Tech
    "PROFESSIONISTI": "-1004334924733",         # Enertekno Professionisti & Consulenti
    "ENTI": "-1004352243891"                    # Enertekno Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

MODELLO_PRIMARIO = "gemini-3.8-flash"
MODELLO_FALLBACK = "gemini-2.5-flash"

PAROLE_CHIAVE_ENERGY = [
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "comunità energet", "cer", "5.0", "decarbonizz", "clima", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica",
    "terziario", "albergh", "turismo", "logistica", "direzionale", "conto termico"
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
# TRASMISSIONE TELEGRAM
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
# PRE-FILTRO LOCALE
# -------------------------------------------------------------
def ha_attinenza_energetica(titolo, testo):
    contenuto = (titolo + " " + testo).lower()
    return any(parola in contenuto for parola in PAROLE_CHIAVE_ENERGY)

# -------------------------------------------------------------
# RACCOLTA FONTI (PRIORITÀ A FONTI OPERATIVE E BANDI REGIONALI)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi Operativi"},
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Opportunità"},
        {"url": "https://bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Bandi"},
        {"url": "https://bandi.regione.piemonte.it/contributi-finanziamenti", "fonte": "Regione Piemonte - Bandi"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi"},
        {"url": "https://www.mit.gov.it/comunicazione/news", "fonte": "MIT - News"}
    ]

    for sito in siti_prioritari:
        try:
            r = requests.get(sito['url'], headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}, timeout=10)
            soup = BeautifulSoup(r.text, 'html.parser')
            trovati = 0
            for a in soup.find_all('a', href=True):
                href = a['href']
                testo = a.get_text(strip=True)
                if len(testo) > 20 and any(k in href.lower() for k in ['bando', 'news', 'avviso', 'contribut', 'transizione', 'efficienza']):
                    if href.startswith('/'):
                        from urllib.parse import urljoin
                        href = urljoin(sito['url'], href)
                    novita_prioritarie.append({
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

    feed_rss = [
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea"},
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"}
    ]

    for feed in feed_rss:
        try:
            dati = feedparser.parse(feed['url'])
            for voce in dati.entries[:4]:
                if hasattr(voce, 'link'):
                    novita_secondarie.append({
                        "id": voce.link,
                        "titolo": getattr(voce, 'title', 'Aggiornamento'),
                        "link": voce.link,
                        "fonte": feed['fonte']
                    })
        except Exception:
            pass

    return novita_prioritarie + novita_secondarie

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
# VALUTAZIONE AI VERTICALE
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei il Direttore Tecnico e Finanziario per i servizi energetici di Enertekno e dello Sportello Obiettivo Ambiente.
    Fonte: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    Istruzioni:
    Valuta se riguarda: efficienza energetica, FER, Transizione 5.0, crediti d'imposta, CER, Conto Termico, incentivi per manifattura, terziario, direzionale, alberghiero o logistica.
    Se NON pertinente, rispondi: {{"pertinente": false}}

    Se PERTINENTE, compila i target interessati (tra PMI, INSTALLATORI, PROFESSIONISTI, ENTI) indicando anche i settori specifici:
    {{
      "pertinente": true,
      "rating": 4,
      "settori_coinvolti": "Manifattura, Terziario, Logistica, Alberghi",
      "hashtag": "#Transizione50 #EfficienzaEnergetica #FondoPerduto",
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara dell'opportunità",
          "ente": "Ente erogatore",
          "agevolazione_liquidita": "Entità del contributo/credito",
          "requisiti_accesso": "Soggetti e settori ammessi",
          "scadenza": "Scadenza bando",
          "azione_immediata": "Azione consigliata per l'azienda"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo",
          "ente": "Ente",
          "tecnologie_impianti": "Tecnologie ammesse",
          "stato_piattaforma": "Iter/Portale",
          "leva_commerciale": "Argomento per chiudere cantieri",
          "scadenza": "Scadenza"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo normativo",
          "ente": "Autorità",
          "norma_riferimento": "Quadro normativo",
          "asseverazioni_dnsh": "Parametri e perizie necessarie",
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

    client = genai.Client(api_key=GEMINI_API_KEY)
    modelli = [MODELLO_PRIMARIO, MODELLO_FALLBACK]

    for mod in modelli:
        try:
            print(f"    [AI] Analisi con {mod}...")
            response = client.models.generate_content(
                model=mod,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                ),
            )
            raw_text = response.text.strip()
            time.sleep(14)
            return json.loads(raw_text)

        except Exception as e:
            err = str(e)
            if "503" in err or "high demand" in err.lower():
                print(f"    [503 Sovraccarico su {mod}] Attesa 10s e passaggio al modello fallback...")
                time.sleep(10)
                continue
            elif "429" in err or "quota" in err.lower():
                print(f"    [429 Quota su {mod}] Attesa sblocco finestra 45s...")
                time.sleep(45)
                try:
                    response = client.models.generate_content(
                        model=mod,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                        ),
                    )
                    return json.loads(response.text.strip())
                except Exception as retry_err:
                    print(f"    [Retry fallito] {retry_err}")
                    return {"pertinente": False}
            else:
                print(f"    [Errore con {mod}] {e}")
                time.sleep(5)
                continue

    return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH MULTI-CANALE (DOPPIO BINARIO PMI + ALTRI CANALI)
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    rating = dati.get("rating", 3)
    stelle = "⭐" * max(1, min(5, int(rating)))
    settori = dati.get("settori_coinvolti", "PMI, Industria, Terziario")
    hashtag = dati.get("hashtag", "#TransizioneEcologica #Enertekno")
    allegati = dati.get("documenti_utili", [])

    allegati_str = ""
    if allegati:
        allegati_str = "\n📎 *Documenti allegati:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n" for doc in allegati
        )

    # 1A. CANALE DIRETTO ENERTEKNO - PMI
    if "PMI" in schede and CANALI.get("PMI_ENERTEKNO"):
        s = schede["PMI"]
        msg_enertekno = (
            f"💼 *OPPORTUNITÀ INCENTIVI PER PMI & TERZIARIO*\n"
            f"Valutazione Enertekno: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏭 *Settori target:* {settori}\n"
            f"🏛 *Ente:* {s.get('ente')} ({fonte_originale})\n"
            f"💰 *Agevolazione:* {s.get('agevolazione_liquidita')}\n"
            f"🏢 *Chi può accedere:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Tempistiche:* {s.get('scadenza')}\n\n"
            f"🎯 *Cosa fare subito:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa_ek = quote(f"Salve Enertekno, vorrei richiedere un pre-screening sul bando: {s.get('titolo')}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Enertekno", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}],
                [{"text": "📄 Scheda Ufficiale & Fonte", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_enertekno, reply_markup=tastiera_ek)

    # 1B. CANALE OBIETTIVO AMBIENTE - SPORTELLO ENERGIA (WHITE-LABEL)
    if "PMI" in schede and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        msg_obiettivo = (
            f"🌱 *SPORTELLO TRANSIZIONE ENERGETICA & INCENTIVI*\n"
            f"*Obiettivo Ambiente | Area Sostenibilità*\n"
            f"Indice di convenienza: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏭 *Comparti ammessi:* {settori}\n"
            f"🏛 *Istituzione:* {s.get('ente')}\n"
            f"💶 *Contributo/Credito:* {s.get('agevolazione_liquidita')}\n"
            f"📋 *Requisiti di accesso:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"💡 *Indicazione operativa per l'impresa:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag} #ObiettivoAmbiente #Sostenibilita"
        )
        # Il messaggio WA permette di identificare all'istante che il lead arriva dal loro canale
        testo_wa_oa = quote(f"Salve, vi contatto tramite lo Sportello Energia di Obiettivo Ambiente per una verifica sul bando: {s.get('titolo')}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Check-up Gratuito su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}],
                [{"text": "📄 Scheda Ufficiale & Dettagli", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_obiettivo, reply_markup=tastiera_oa)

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
        testo_wa = quote(f"Salve Enertekno, ho pratiche/clienti per: {s.get('titolo')}. Vorrei supporto tecnico.")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Supporto Pratiche su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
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
        testo_wa = quote(f"Salve Enertekno, vorrei approfondire la conformità tecnica per: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Collabora con Enertekno su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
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
        testo_wa = quote(f"Salve Enertekno, siamo un Ente locale e vorremmo assistenza RUP per: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Assistenza RUP su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Bando e Modulistica", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["ENTI"], msg, reply_markup=tastiera)

# -------------------------------------------------------------
# AVVIO OPERATIVO
# -------------------------------------------------------------
def avvia_agente():
    print("=== AVVIO MONITORAGGIO MULTI-CANALE ENERTEKNO ===")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente.")
        return

    init_db()

    voci = estrai_novita_fonti()
    print(f"Scansione completata: trovati {len(voci)} elementi complessivi.")

    conteggio_inviati = 0
    chiamate_ai_effettuate = 0
    MAX_CHIAMATE_AI = 8  # Fino a 8 verifiche per esecuzione
    TARGET_INVII = 2     # Stop dopo 2 bandi qualificati inoltrati

    for idx, voce in enumerate(voci, start=1):
        if conteggio_inviati >= TARGET_INVII or chiamate_ai_effettuate >= MAX_CHIAMATE_AI:
            print(f"\n[Completamento ciclo] Inviati {conteggio_inviati} schede, eseguite {chiamate_ai_effettuate} chiamate AI.")
            break

        id_elemento = voce["id"]
        if elemento_gia_notificato(id_elemento):
            continue

        testo, allegati = analizza_pagina(voce["link"])
        if len(testo) < 80:
            registra_elemento(id_elemento)
            continue

        if not ha_attinenza_energetica(voce["titolo"], testo):
            registra_elemento(id_elemento)
            continue

        print(f"\n[{idx}/{len(voci)}] Elaborazione: {voce['titolo'][:45]}...")
        chiamate_ai_effettuate += 1
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Inoltro schede per i target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati += 1
        else:
            print("  -> Valutato dall'AI come non pertinente.")

        registra_elemento(id_elemento)

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
