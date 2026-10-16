import os
import re
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
import google.generativeai as genai
from datetime import datetime, timedelta

# -------------------------------------------------------------
# CONFIGURAZIONE BOT E 4 CANALI TELEGRAM
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"

CANALI = {
    "PMI": "-1004401878723",            # Enertekno - Imprese & PMI
    "INSTALLATORI": "-1004405148343",   # Enertekno - Installatori Tech
    "PROFESSIONISTI": "-1004334924733", # Enertekno - Professionisti & Consulenti
    "ENTI": "-1004352243891"            # Enertekno - Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
NOME_MODELLO_ATTIVO = None

# -------------------------------------------------------------
# GESTIONE ARCHIVIO STORICO (SQLite)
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
# TRASMISSIONE TELEGRAM PROTETTA
# -------------------------------------------------------------
def invia_telegram(chat_id, testo):
    token = str(TELEGRAM_BOT_TOKEN).strip()
    url_api = f"https://api.telegram.org/bot{token}/sendMessage"
    
    # Rimuove eventuali caratteri Markdown accidentali nell'URL
    url_api = re.sub(r'\[.*?\]\((.*?)\)', r'\1', url_api).replace("[", "").replace("]", "")

    payload = {
        "chat_id": chat_id,
        "text": testo,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    try:
        r = requests.post(url_api, json=payload, timeout=15)
        if r.status_code != 200:
            payload.pop("parse_mode", None)
            r2 = requests.post(url_api, json=payload, timeout=15)
            print(f"  [Telegram] Inviato in testo semplice a {chat_id} (Status: {r2.status_code})")
        else:
            print(f"  [Telegram OK] Consegnato a {chat_id}")
    except Exception as e:
        print(f"  [Telegram ERRORE] Impossibile inviare a {chat_id}: {e}")

# -------------------------------------------------------------
# SELEZIONE AUTOMATICA MODELLO GEMINI
# -------------------------------------------------------------
def ottieni_modello_funzionante():
    global NOME_MODELLO_ATTIVO
    if NOME_MODELLO_ATTIVO:
        return NOME_MODELLO_ATTIVO

    preferiti = [
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-2.0-flash-exp",
        "gemini-1.5-flash-latest",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
        "gemini-pro"
    ]

    try:
        modelli_raw = list(genai.list_models())
        disponibili = [
            m.name.replace("models/", "")
            for m in modelli_raw
            if "generateContent" in getattr(m, "supported_generation_methods", [])
        ]
        print(f"Modelli abilitati sulla tua chiave API: {disponibili}")

        for p in preferiti:
            if p in disponibili:
                NOME_MODELLO_ATTIVO = p
                print(f"Modello selezionato: {NOME_MODELLO_ATTIVO}")
                return NOME_MODELLO_ATTIVO

        if disponibili:
            NOME_MODELLO_ATTIVO = disponibili[0]
            print(f"Modello fallback selezionato: {NOME_MODELLO_ATTIVO}")
            return NOME_MODELLO_ATTIVO
    except Exception as e:
        print(f"Controllo modelli fallito ({e}), fallback a gemini-2.0-flash")

    NOME_MODELLO_ATTIVO = "gemini-2.0-flash"
    return NOME_MODELLO_ATTIVO

# -------------------------------------------------------------
# CALENDARIO GIORNATE GREEN
# -------------------------------------------------------------
def controlla_giornate_speciali():
    oggi = datetime.now()
    giorni_da_controllare = 3 if oggi.weekday() == 4 else 1
    
    giornate_green = {
        "02-16": "Giornata Nazionale del Risparmio Energetico (M'illumino di Meno)",
        "03-18": "Giornata Mondiale del Riciclo",
        "03-22": "Giornata Mondiale dell'Acqua",
        "04-22": "Giornata della Terra (Earth Day)",
        "06-05": "Giornata Mondiale dell'Ambiente",
        "07-25": "Earth Overshoot Day GLOBALE (Data indicativa)",
        "09-22": "Giornata Mondiale senza Auto"
    }

    for i in range(1, giorni_da_controllare + 1):
        giorno_target = oggi + timedelta(days=i)
        chiave_data = giorno_target.strftime("%m-%d")
        
        if chiave_data in giornate_green:
            nome_evento = giornate_green[chiave_data]
            quando = "Domani" if i == 1 else ("Dopodomani" if i == 2 else "Lunedì")

            messaggio = (
                f"🌍 *PROMEMORIA GREEN*\n\n"
                f"{quando} si celebra la *{nome_evento}*!\n\n"
                f"🌱 Un'occasione per promuovere la sostenibilità e la transizione ecologica."
            )
            for chat_id in CANALI.values():
                invia_telegram(chat_id, messaggio)
            print(f"Inviato promemoria per: {nome_evento}")

# -------------------------------------------------------------
# RACCOLTA FONTI (RSS + Scraping Pagine Operative)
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
        # Sezioni operative GSE
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi Operativi"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        
        # Ministeri
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi"},
        {"url": "https://www.mit.gov.it/comunicazione/news", "fonte": "MIT - News"},
        
        # Regioni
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
# ANALISI VERTICALE TARGET-BASED CON GEMINI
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
    Valuta se riguarda transizione energetica, rinnovabili (FER), efficienza energetica, crediti d'imposta (Transizione 5.0), bandi o normative ambientali.
    Se NON pertinente, rispondi: {{"pertinente": false}}

    Se PERTINENTE, rispondi con un JSON valido strutturato così:
    {{
      "pertinente": true,
      "rating": 4,
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara",
          "ente": "Ente erogatore",
          "agevolazione_liquidita": "Entità contributo/credito",
          "requisiti_accesso": "Soggetti ammessi",
          "scadenza": "Termini e scadenze",
          "azione_immediata": "Azione consigliata"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo",
          "ente": "Ente",
          "tecnologie_impianti": "Tecnologie ammesse",
          "stato_piattaforma": "Apertura sportello o iter",
          "leva_commerciale": "Argomento di vendita",
          "scadenza": "Scadenza"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo normativo",
          "ente": "Autorità",
          "norma_riferimento": "Articolo/Decreto",
          "asseverazioni_dnsh": "Parametri e asseverazioni",
          "cumulabilita": "Cumulabilità",
          "scadenza": "Termini"
        }},
        "ENTI": {{
          "titolo": "Titolo per la PA",
          "ente": "Ente",
          "dotazione_copertura": "Fondo stanziato",
          "spese_ammissibili": "Interventi finanziati",
          "ruolo_rup": "Indicazioni per il RUP",
          "scadenza": "Scadenza"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome file", "url": "https://..."}}]
    }}
    (Compila all'interno di 'schede' solo i target effettivamente interessati).
    """

    try:
        modello_nome = ottieni_modello_funzionante()
        model = genai.GenerativeModel(modello_nome)
        res = model.generate_content(prompt)
        raw_text = res.text.strip()
        
        # Pulizia da blocchi di formattazione markdown
        if raw_text.startswith("```json"):
            raw_text = raw_text[7:]
        if raw_text.startswith("```"):
            raw_text = raw_text[3:]
        if raw_text.endswith("```"):
            raw_text = raw_text[:-3]
        
        return json.loads(raw_text.strip())
    except Exception as e:
        print(f"    [Errore elaborazione Gemini] {e}")
        return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH TELEGRAM PERSONALIZZATO
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    rating = dati.get("rating", 3)
    stelle = "⭐" * max(1, min(5, int(rating)))
    allegati = dati.get("documenti_utili", [])

    allegati_str = ""
    if allegati:
        allegati_str = "\n📎 *Documenti & Linee Guida:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n" for doc in allegati
        )

    # 1. CANALE PMI
    if "PMI" in schede and CANALI.get("PMI"):
        s = schede["PMI"]
        msg = (
            f"💼 *OPPORTUNITÀ INCENTIVI PER PMI*\n"
            f"Valutazione Enertekno: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Ente erogatore:* {s.get('ente')} ({fonte_originale})\n"
            f"💰 *Agevolazione:* {s.get('agevolazione_liquidita')}\n"
            f"🏢 *Chi può accedere:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Tempistiche:* {s.get('scadenza')}\n\n"
            f"🎯 *Cosa fare subito:*\n{s.get('azione_immediata')}\n\n"
            f"🔗 [Accedi alla fonte ufficiale]({url_fonte})\n"
            f"{allegati_str}\n"
            f"💡 *Vuoi verificare l'accesso per la tua azienda?*\n"
            f"Contatta il team Enertekno per uno screening preliminare gratuito."
        )
        invia_telegram(CANALI["PMI"], msg)

    # 2. CANALE INSTALLATORI
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        msg = (
            f"🔧 *RADAR TECNICO & CANTIERI*\n"
            f"Opportunità commerciale: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Ente:* {s.get('ente')} ({fonte_originale})\n"
            f"⚙️ *Tecnologie ammesse:* {s.get('tecnologie_impianti')}\n"
            f"🖥 *Stato Portale / Invio:* {s.get('stato_piattaforma')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"💼 *Leva commerciale per i clienti:*\n{s.get('leva_commerciale')}\n\n"
            f"🔗 [Documentazione tecnica ufficiale]({url_fonte})\n"
            f"{allegati_str}\n"
            f"🤝 *Hai preventivi o pratiche aperte sul portale GSE?*\n"
            f"Enertekno supporta gli installatori partner nella gestione tecnica e documentale."
        )
        invia_telegram(CANALI["INSTALLATORI"], msg)

    # 3. CANALE PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg = (
            f"📐 *ANALISI NORMATIVA & ASSEVERAZIONI*\n"
            f"Rilevanza tecnica: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità emanante:* {s.get('ente')} ({fonte_originale})\n"
            f"⚖️ *Quadro normativo:* {s.get('norma_riferimento')}\n"
            f"📑 *Parametri tecnici & DNSH:* {s.get('asseverazioni_dnsh')}\n"
            f"🔄 *Cumulabilità:* {s.get('cumulabilita')}\n"
            f"⏳ *Decorrenza / Termini:* {s.get('scadenza')}\n\n"
            f"🔗 [Testo Ufficiale / Circolare]({url_fonte})\n"
            f"{allegati_str}\n"
            f"🤝 *Collabora con Enertekno:* affianchiamo professionisti e studi tecnici con diagnosi energetiche strumentali ex-ante/ex-post."
        )
        invia_telegram(CANALI["PROFESSIONISTI"], msg)

    # 4. CANALE ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        msg = (
            f"🏛 *FONDI & TRANSIZIONE PER LA PA*\n"
            f"Indice di priorità: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Istituzione:* {s.get('ente')} ({fonte_originale})\n"
            f"💶 *Copertura finanziaria:* {s.get('dotazione_copertura')}\n"
            f"📋 *Interventi ammissibili:* {s.get('spese_ammissibili')}\n"
            f"⏱ *Indicazioni operative per il RUP:*\n{s.get('ruolo_rup')}\n"
            f"⏳ *Scadenza candidature:* {s.get('scadenza')}\n\n"
            f"🔗 [Bando e modulistica]({url_fonte})\n"
            f"{allegati_str}\n"
            f"🏛 *Supporto specialistico al RUP:* Enertekno affianca la PA dalla diagnosi preliminare alla progettazione esecutiva."
        )
        invia_telegram(CANALI["ENTI"], msg)

# -------------------------------------------------------------
# AVVIO OPERATIVO (PRODUZIONE)
# -------------------------------------------------------------
def avvia_agente():
    print("=== AVVIO MONITORAGGIO ENERTEKNO ===")

    # AGGIUNGI QUESTE DUE RIGHE PER SVUOTARE LA MEMORIA:
    if os.path.exists("storico.db"):
        os.remove("storico.db")
    
    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY non configurata.")
        return

    genai.configure(api_key=GEMINI_API_KEY)
    init_db()

    # Controllo ricorrenze ambientali
    controlla_giornate_speciali()

    voci = estrai_novita_fonti()
    print(f"Scansione completata: trovati {len(voci)} elementi complessivi.")

    conteggio_inviati = 0
    for idx, voce in enumerate(voci, start=1):
        id_elemento = voce["id"]
        
        # Filtro storico: salta gli articoli già notificati
        if elemento_gia_notificato(id_elemento):
            continue

        print(f"\n[{idx}/{len(voci)}] Fonte: {voce['fonte']} | Titolo: {voce['titolo'][:45]}...")
        testo, allegati = analizza_pagina(voce["link"])
        
        if len(testo) < 80:
            print("  -> Testo non sufficiente, registrato e saltato.")
            registra_elemento(id_elemento)
            continue

        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Inoltro schede per i target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati += 1
        
        registra_elemento(id_elemento)

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
