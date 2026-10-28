import os
import re
import time
import json
import sqlite3
import random
import requests
import feedparser
from bs4 import BeautifulSoup
from urllib.parse import quote, urlparse, urlunparse, urljoin
from google import genai
from google.genai import types
from datetime import datetime, timedelta

# -------------------------------------------------------------
# CONFIGURAZIONE CANALI E CONTATTI
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
WHATSAPP_NUMERO = "393517591236"

CANALI = {
    "PMI_ENERTEKNO": "-1004401878723",          # Canale Diretto Enertekno
    "OBIETTIVO_AMBIENTE": "-1004296691972",     # Sportello Obiettivo Ambiente
    "INSTALLATORI": "-1004405148343",           # Installatori Tech
    "PROFESSIONISTI": "-1004334924733",         # Professionisti & Consulenti
    "ENTI": "-1004352243891"                    # Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

MODELLI_DISPONIBILI = [
    "gemini-2.5-flash",
    "gemini-3.8-flash"
]

# -------------------------------------------------------------
# CALENDARIO DELLE RICORRENZE ENERGETICHE & AMBIENTALI
# -------------------------------------------------------------
RICORRENZE_ANNUALI = {
    "10-22": {
        "titolo": "Giornata Mondiale dell'Energia (World Energy Day)",
        "tema": "Sicurezza degli approvvigionamenti, transizione verso fonti rinnovabili e competitività delle imprese manifatturiere.",
        "priorita_imprese": "Efficienza dei cicli produttivi, autoproduzione fotovoltaica e gestione dei picchi di potenza.",
        "azione_desk": "Audit preliminare dei carichi elettrici e termici per definire il piano di decarbonizzazione aziendale."
    },
    "10-24": {
        "titolo": "Giornata Mondiale di Azione per il Clima",
        "tema": "Riduzione della Carbon Footprint e percorsi Net-Zero per le catene di fornitura industriali.",
        "priorita_imprese": "Quantificazione delle emissioni Scope 1 e Scope 2 e conformità ai criteri di sostenibilità di filiera.",
        "azione_desk": "Valutazione dell'impatto emissivo aziendale e strategie di elettrificazione dei consumi."
    },
    "02-16": {
        "titolo": "Giornata Nazionale del Risparmio Energetico (M'illumino di Meno)",
        "tema": "Cultura dell'efficienza energetica, riduzione degli sprechi occulti e razionalizzazione dei consumi.",
        "priorita_imprese": "Eliminazione consumi passivi, sensori IoT e sistemi intelligenti BEMS negli edifici produttivi.",
        "azione_desk": "Campagna di rilievi termografici e monitoraggio carichi per abbattere i costi operativi."
    },
    "03-05": {
        "titolo": "Giornata Mondiale dell'Efficienza Energetica",
        "tema": "Principio 'Energy Efficiency First' applicato ai distretti produttivi e terziari.",
        "priorita_imprese": "Sostituzione motori elettrici ad alto rendimento, recupero termico e coibentazione tecnica.",
        "azione_desk": "Diagnosi Energetica conforme alla norma UNI CEI EN 16247 con identificazione interventi a massimo ROI."
    },
    "04-22": {
        "titolo": "Giornata Mondiale della Terra (Earth Day)",
        "tema": "Tutela degli ecosistemi e transizione ecologica integrale delle attività economiche.",
        "priorita_imprese": "Integrazione fattori ESG e conformità alla tassonomia verde europea.",
        "azione_desk": "Analisi integrata salute-sicurezza-ambiente e sostenibilità per banche e committenti."
    },
    "06-05": {
        "titolo": "Giornata Mondiale dell'Ambiente (World Environment Day)",
        "tema": "Lotta all'inquinamento, bioeconomia e transizione circolare delle risorse industriali.",
        "priorita_imprese": "Recupero energetico da scarti, utilizzo di biometano e fotovoltaico su coperture industriali.",
        "azione_desk": "Screening di conformità ambientale integrato alle opportunità di incentivo per la bioedilizia."
    }
}

# -------------------------------------------------------------
# PRE-FILTRI MULTI-LIVELLO
# -------------------------------------------------------------
PAROLE_FINANZA = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "bilancio", "manovra", "dpb", "voucher", "cciaa", "camera di commercio",
    "interpello", "faq", "circolare", "chiariment", "vademecum", "delibera", "dgr"
]

PAROLE_ENERGIA = [
    "transizione energetica",
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "comunità energet", "cer", "5.0", "decarbonizz", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica",
    "conto termico", "terziario", "climatizzaz", "cogeneraz", "ecobonus", "enea", "arera"
]

PAROLE_DECARBONIZZAZIONE_TREND = [
    "transizione energetica",
    "decarbonizzaz", "carbon footprint", "scope 1", "scope 2", "scope 3",
    "cbam", "ets", "csrd", "esg", "bilancio di sostenibilità", "case green",
    "direttiva epbd", "net zero", "emissioni zero", "tassonomia ue",
    "transizione ecologica", "mix energetico", "prezzo pun", "mercato elettrico",
    "ppa", "agrivoltaico", "idrogeno verde", "biometano industriale"
]

PAROLE_ESCLUSIONE = [
    "marchi+", "disegni+", "brevetti+", "startup innovativa", "voucher connettività"
]

# -------------------------------------------------------------
# ARCHIVIO DI BACKUP: FOCUS OPERATIVI SETTIMANALI
# -------------------------------------------------------------
FOCUS_SETTIMANALI = [
    {
        "chiave": "focus_transizione_50",
        "titolo": "Transizione 5.0: Integrazione Fotovoltaico e Sistemi BEMS nei Processi Produttivi",
        "ente": "MIMIT / GSE",
        "agevolazione": "Credito d'imposta fino al 45% degli investimenti",
        "requisiti": "Riduzione consumi >= 3% per stabilimento o >= 5% per processo con perizia EGE",
        "settori": "Manifattura, Agroalimentare, Plastica, Terziario Energivoro",
        "scadenza": "Sportello operativo attivo",
        "azione": "Eseguire il calcolo della baseline energetica ex-ante prima dell'ordine delle macchine.",
        "nota_oa": "I consulenti di Obiettivo Ambiente coordinano la perizia tecnica asseverata tramite il Desk Tecnico Enertekno."
    },
    {
        "chiave": "focus_conto_termico_civile",
        "titolo": "Conto Termico 3.0: Riqualificazione Centrali Termiche per Alberghi e Strutture Direzionali",
        "ente": "GSE",
        "agevolazione": "Incentivo a fondo perduto fino al 65% della spesa erogato direttamente su c/c",
        "requisiti": "Sostituzione generatori a combustibile fossile con pompe di calore ad alta efficienza o ibridi",
        "settori": "Alberghi, Resort, Cliniche, Centri Direzionali, Commercio",
        "scadenza": "Misura a sportello continuativo",
        "azione": "Raccogliere le bollette gas/energia dell'ultimo biennio per quantificare l'incentivo GSE spettante.",
        "nota_oa": "Supporto completo dall'audit preliminare dell'involucro/impianto all'inoltro sul portale GSE."
    },
    {
        "chiave": "focus_voucher_cciaa_doppia_transizione",
        "titolo": "Voucher Camerali per la Sostenibilità Energetica e Diagnosi D.Lgs 102/14",
        "ente": "Camere di Commercio (Unioncamere)",
        "agevolazione": "Contributo a fondo perduto fino al 70% (massimale medio 5.000€ - 10.000€)",
        "requisiti": "PMI con sede operativa iscritta al Registro Imprese della provincia di riferimento",
        "settori": "Tutti i comparti PMI (Manifatturiero, Terziario, Servizi, Logistica)",
        "scadenza": "Bandi a sportello periodico su base provinciale",
        "azione": "Verificare lo stanziamento della propria CCIAA per finanziare la Diagnosi Energetica a costo quasi azzerato.",
        "nota_oa": "Obiettivo Ambiente predispone il dossier tecnico per la rendicontazione del voucher camerale."
    },
    {
        "chiave": "focus_cer_imprese",
        "titolo": "Comunità Energetiche Rinnovabili (CER): Autoconsumo Virtuale per Grandi Coperture e Logistica",
        "ente": "MASE / GSE",
        "agevolazione": "Tariffa incentivante ventennale sull'energia condivisa + contributo PNRR fino al 40%",
        "requisiti": "Connessione sotto la medesima cabina primaria di distribuzione (AT/MT o MT/BT)",
        "settori": "Logistica, Magazzini, Centri Commerciali, Distretti Industriali",
        "scadenza": "Plafond PNRR attivo",
        "azione": "Mappatura delle superfici piane di copertura e verifica della cabina primaria di appartenenza.",
        "nota_oa": "Studio di fattibilità tecnico-legale per la costituzione o l'ingresso nella Comunità Energetica."
    }
]

# -------------------------------------------------------------
# DATABASE E GESTIONE SCHEMA AUTOMATICA
# -------------------------------------------------------------
def normalizza_url(url):
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, '', '', ''))

def init_db():
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS elementi_notificati (
            id TEXT PRIMARY KEY,
            data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            tipologia TEXT DEFAULT 'bando'
        )
    """)
    c.execute("PRAGMA table_info(elementi_notificati)")
    colonne = [col[1] for col in c.fetchall()]
    if 'tipologia' not in colonne:
        print("  [Database] Aggiornamento schema: aggiunta colonna 'tipologia'...")
        c.execute("ALTER TABLE elementi_notificati ADD COLUMN tipologia TEXT DEFAULT 'bando'")

    c.execute("""
        CREATE TABLE IF NOT EXISTS archivio_schede (
            id TEXT PRIMARY KEY,
            titolo TEXT,
            target TEXT,
            testo_scheda TEXT,
            data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS stato_bot (
            chiave TEXT PRIMARY KEY,
            valore TEXT
        )
    """)

    conn.commit()
    conn.close()

def elemento_gia_notificato(identificativo):
    identificativo_norm = normalizza_url(identificativo) if identificativo.startswith('http') else identificativo
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("SELECT id FROM elementi_notificati WHERE id = ?", (identificativo_norm,))
    trovato = c.fetchone() is not None
    conn.close()
    return trovato

def registra_elemento(identificativo, tipologia='bando'):
    identificativo_norm = normalizza_url(identificativo) if identificativo.startswith('http') else identificativo
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO elementi_notificati (id, tipologia) VALUES (?, ?)", (identificativo_norm, tipologia))
    conn.commit()
    conn.close()

def salva_scheda_archivio(id_scheda, titolo, target, testo_scheda):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO archivio_schede (id, titolo, target, testo_scheda)
        VALUES (?, ?, ?, ?)
    """, (id_scheda, titolo, target, testo_scheda))
    conn.commit()
    conn.close()

def cerca_archivio(query_testo, limite=2):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    param = f"%{query_testo.lower()}%"
    c.execute("""
        SELECT titolo, testo_scheda FROM archivio_schede
        WHERE LOWER(titolo) LIKE ? OR LOWER(testo_scheda) LIKE ?
        ORDER BY data_inserimento DESC LIMIT ?
    """, (param, param, limite))
    risultati = c.fetchall()
    conn.close()
    return risultati

def leggi_stato_bot(chiave, default="0"):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("SELECT valore FROM stato_bot WHERE chiave = ?", (chiave,))
    riga = c.fetchone()
    conn.close()
    return riga[0] if riga else default

def scrivi_stato_bot(chiave, valore):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO stato_bot (chiave, valore) VALUES (?, ?)", (chiave, str(valore)))
    conn.commit()
    conn.close()

def notifiche_inviate_ultimi_giorni(giorni=7):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    limite = (datetime.now() - timedelta(days=giorni)).strftime('%Y-%m-%d %H:%M:%S')
    c.execute("""
        SELECT COUNT(*) FROM elementi_notificati 
        WHERE data_inserimento >= ? 
          AND (tipologia IS NULL OR tipologia NOT IN ('scartato', 'non_pertinente'))
    """, (limite,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio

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
            print(f"    [Telegram] Fallback a testo normale su {chat_id} (Status: {r2.status_code})")
        else:
            print(f"    [Telegram OK] Recapitato su {chat_id}")
    except Exception as e:
        print(f"    [Telegram ERRORE] {e}")

# -------------------------------------------------------------
# BOT BIDIREZIONALE: COMANDI INTERATTIVI
# -------------------------------------------------------------
def elabora_comandi_telegram_in_arrivo():
    token = str(TELEGRAM_BOT_TOKEN).strip()
    last_update_id = int(leggi_stato_bot("last_telegram_update_id", "0"))
    url = f"https://api.telegram.org/bot{token}/getUpdates?offset={last_update_id + 1}&timeout=5"

    try:
        r = requests.get(url, timeout=10)
        if r.status_code != 200:
            return
        dati = r.json()
        aggiornamenti = dati.get("result", [])
        if not aggiornamenti:
            return

        print(f"\n[Telegram Bot Interattivo] Ricevuti {len(aggiornamenti)} messaggi/comandi...")

        max_id = last_update_id
        for upd in aggiornamenti:
            upd_id = upd.get("update_id", 0)
            if upd_id > max_id:
                max_id = upd_id

            msg = upd.get("message", {})
            testo = msg.get("text", "").strip()
            chat_id = msg.get("chat", {}).get("id")

            if not testo or not chat_id:
                continue

            if testo.startswith("/start") or testo.startswith("/help"):
                guida = (
                    "👋 *Desk Energetico Enertekno & Obiettivo Ambiente*\n\n"
                    "Comandi disponibili per interrogare l'archivio:\n"
                    "🔍 `/cerca <parola>` : cerca tra le schede salvate (es. `/cerca fotovoltaico`)\n"
                    "📊 `/focus` : ricevi la scheda tecnica di una misura attiva di riferimento\n"
                    "📞 `/contatti` : recapiti diretti per assistenza su perizie e diagnosi"
                )
                invia_telegram(chat_id, guida)

            elif testo.startswith("/cerca"):
                termine = testo.replace("/cerca", "").strip()
                if not termine:
                    invia_telegram(chat_id, "⚠️ Inserisci un termine di ricerca, ad esempio: `/cerca fotovoltaico`")
                else:
                    risultati = cerca_archivio(termine, limite=2)
                    if not risultati:
                        invia_telegram(chat_id, f"Nessun bando o scheda trovata per: *{termine}*.")
                    else:
                        invia_telegram(chat_id, f"🔎 *Trovati {len(risultati)} risultati per '{termine}':*")
                        for tit, corpo in risultati:
                            invia_telegram(chat_id, f"📌 *{tit}*\n\n{corpo[:1200]}")

            elif testo.startswith("/focus"):
                f = random.choice(FOCUS_SETTIMANALI)
                scheda_focus = (
                    f"🏢 *FOCUS TECNICO SU RICHIESTA*\n\n"
                    f"📌 *{f['titolo']}*\n"
                    f"🏛 *Ente:* {f['ente']}\n"
                    f"💰 *Agevolazione:* {f['agevolazione']}\n"
                    f"🏭 *Target:* {f['settori']}\n\n"
                    f"🎯 *Azione immediata:*\n{f['azione']}"
                )
                invia_telegram(chat_id, scheda_focus)

            elif testo.startswith("/contatti"):
                recapito = (
                    "📞 *Desk Tecnico & Supporto Bandi*\n"
                    f"WhatsApp Ufficio Tecnico: +{WHATSAPP_NUMERO}\n"
                    "Email: info@enertekno.it | sostenibilita@obiettivoambiente.com"
                )
                invia_telegram(chat_id, recapito)

        scrivi_stato_bot("last_telegram_update_id", max_id)

    except Exception as e:
        print(f"  [Telegram Polling Warning] {e}")

# -------------------------------------------------------------
# GESTIONE RICORRENZE CELEBRATIVE
# -------------------------------------------------------------
def verifica_e_invia_ricorrenza():
    oggi_str = datetime.now().strftime("%m-%d")
    anno_corrente = datetime.now().strftime("%Y")
    
    if oggi_str in RICORRENZE_ANNUALI:
        info_evento = RICORRENZE_ANNUALI[oggi_str]
        chiave_evento = f"ricorrenza_{anno_corrente}_{oggi_str}"

        if elemento_gia_notificato(chiave_evento):
            return False

        print(f"\n🎉 [RICORRENZA RILEVATA] Oggi è la: {info_evento['titolo']}")

        if CANALI.get("OBIETTIVO_AMBIENTE"):
            msg_oa = (
                f"🌍 *OBIETTIVO AMBIENTE | NOTA ISTITUZIONALE*\n"
                f"*Dipartimento Sostenibilità & Transizione Energetica*\n\n"
                f"🏛 *Ricorrenza:* {info_evento['titolo']}\n\n"
                f"📜 *Scenario di Riferimento:*\n{info_evento['tema']}\n\n"
                f"🏭 *Priorità Strategica per le Imprese:*\n{info_evento['priorita_imprese']}\n\n"
                f"💡 *Il Ruolo dello Sportello Energia:*\n{info_evento['azione_desk']}\n\n"
                f"#ObiettivoAmbiente #Sostenibilità #Decarbonizzazione #TransizioneEnergetica"
            )
            testo_wa_oa = quote(f"Salve, in merito alla {info_evento['titolo']} vorrei approfondire le strategie di decarbonizzazione per la mia azienda.")
            tastiera_oa = {
                "inline_keyboard": [
                    [{"text": "💬 Richiedi Assessment Energetico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}]
                ]
            }
            invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

        if CANALI.get("PMI_ENERTEKNO"):
            msg_ek = (
                f"🌱 *ENERTEKNO | OSSERVATORIO TRANSIZIONE*\n"
                f"Oggi celebriamo la *{info_evento['titolo']}*\n\n"
                f"📊 *Il punto per le PMI italiane:*\n{info_evento['tema']}\n\n"
                f"🎯 *Dalla celebrazione all'azione pratica:*\n"
                f"{info_evento['priorita_imprese']}\n\n"
                f"⚙️ *Cosa possiamo fare oggi:*\n{info_evento['azione_desk']}\n\n"
                f"#Enertekno #EfficienzaEnergetica #TransizioneEcologica"
            )
            testo_wa_ek = quote(f"Salve Enertekno, vorrei valutare un piano di efficientamento per la mia impresa in occasione della {info_evento['titolo']}.")
            tastiera_ek = {
                "inline_keyboard": [
                    [{"text": "💬 Contatta l'Ufficio Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}]
                ]
            }
            invia_telegram(CANALI["PMI_ENERTEKNO"], msg_ek, reply_markup=tastiera_ek)

        registra_elemento(chiave_evento, tipologia='ricorrenza')
        return True

    return False

# -------------------------------------------------------------
# PRE-FILTRO LOCALE INTEGRATO
# -------------------------------------------------------------
def ha_attinenza_energetica(titolo, testo):
    contenuto = (titolo + " " + testo).lower()
    
    if any(esclusa in contenuto for esclusa in PAROLE_ESCLUSIONE):
        return False
        
    ha_finanza = any(pf in contenuto for pf in PAROLE_FINANZA)
    ha_energia = any(pe in contenuto for pe in PAROLE_ENERGIA)
    ha_decarbonizzazione = any(pd in contenuto for pd in PAROLE_DECARBONIZZAZIONE_TREND)
    
    return (ha_finanza and ha_energia) or (ha_decarbonizzazione and ha_energia)

# -------------------------------------------------------------
# RACCOLTA FONTI: INTEGRATA CON FONTI PRIMARIE (MASE, MIMIT, BUR, ARERA)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        # === 1. LIVELLO ANTICIPO STRATEGICO (FIRME, COMUNICATI, BOZZE DECRETI) ===
        {"url": "https://www.mase.gov.it/comunicati", "fonte": "MASE - Sala Stampa & Comunicati Decreti"},
        {"url": "https://www.mimit.gov.it/it/notizie-stampa", "fonte": "MIMIT - Notizie & Decreti Imprese"},
        {"url": "https://www.arera.it/atti-e-provvedimenti/delibere", "fonte": "ARERA - Delibere & Regolazione Reti"},

        # === 2. BOLLETTINI UFFICIALI REGIONALI (BUR - ATTI PRIMA DELLA SCHEDA BANDO) ===
        {"url": "https://bur.regione.veneto.it/", "fonte": "BUR Regione Veneto - Delibere DGR"},
        {"url": "https://consultazioneburl.servizirl.it/", "fonte": "BURL Regione Lombardia - Serie Ordinaria"},
        {"url": "https://bur.regione.emilia-romagna.it/", "fonte": "BURERT Emilia-Romagna - Atti & Delibere"},

        # === 3. AGGREGATORI NAZIONALI & GSE ===
        {"url": "https://www.incentivi.gov.it/it/catalogo", "fonte": "Incentivi.gov.it - Catalogo Nazionale"},
        {"url": "https://www.unioncamere.gov.it/comunicazione/primo-piano", "fonte": "Unioncamere Nazionale - Bandi Voucher CCIAA"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Chiarimenti"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Avvisi"},

        # === 4. PRESIDI TERRITORIALI DIRETTI (BANDI E CONTROLLO LOCALE) ===
        {"url": "https://www.provincia.treviso.it/index.php/it/bandi-concorsi-e-avvisi/bandi-di-gara", "fonte": "Provincia di Treviso - Bandi"},
        {"url": "https://www.tb.camcom.gov.it/bandi-e-contributi/", "fonte": "CCIAA Treviso-Belluno"},
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Portale Bandi"},
        {"url": "https://bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Portale Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Portale Bandi"},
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
                stringa_controllo = (href + " " + testo).lower()

                if len(testo) > 12 and any(k in stringa_controllo for k in [
                    'transizione energetica',
                    'bando', 'contribut', 'fotovolt', 'energi', 'transizion',
                    'avviso', 'voucher', 'rinnovab', 'sostenibil', 'clima',
                    'accumulo', 'pompa di calore', 'agevolaz', 'intervent', 'decarbonizz',
                    'delibera', 'decreto', 'dgr'
                ]):
                    if href.startswith('/'):
                        href = urljoin(sito['url'], href)
                    elif not href.startswith('http'):
                        continue

                    novita_prioritarie.append({
                        "id": href,
                        "titolo": testo,
                        "link": href,
                        "fonte": sito['fonte']
                    })
                    trovati += 1
                    if trovati >= 10:
                        break
        except Exception:
            pass

    feed_rss = [
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News & Trend"},
        {"url": "https://www.enea.it/it/stampa/news/RSS", "fonte": "ENEA - Efficienza & Decarbonizzazione"},
        {"url": "https://www.mef.gov.it/rss.xml", "fonte": "MEF - Bilancio & Fisco"},
        {"url": "https://www.governo.it/it/feed-rss-notizie.xml", "fonte": "Governo - Comunicati Ufficiali"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea - Green Deal"},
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

# -------------------------------------------------------------
# DOWNLOAD PDF ED ESTRAZIONE MULTIMODALE
# -------------------------------------------------------------
def scarica_primo_pdf(allegati, max_bytes=4*1024*1024):
    for doc in allegati:
        url_file = doc.get("url", "")
        if url_file.lower().endswith(".pdf") or "pdf" in url_file.lower():
            try:
                print(f"    [PDF Download] Scarico allegato disciplinare: {doc.get('nome', 'PDF')[:30]}...")
                r = requests.get(url_file, headers={'User-Agent': 'Mozilla/5.0'}, stream=True, timeout=12)
                if r.status_code == 200:
                    contenuto = bytearray()
                    for chunk in r.iter_content(chunk_size=65536):
                        contenuto.extend(chunk)
                        if len(contenuto) > max_bytes:
                            break
                    return bytes(contenuto), doc.get("nome", "Disciplinare")
            except Exception as e:
                print(f"    [PDF Warning] Impossibile scaricare PDF {url_file[:40]}: {e}")
                return None, None
    return None, None

def analizza_pagina(url):
    try:
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}, timeout=10)
        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for a in soup.find_all('a', href=True):
            href = a['href']
            label = a.get_text(strip=True)
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'guida', 'faq', 'report', 'disciplinare']):
                if href.startswith('/'):
                    href = urljoin(url, href)
                allegati.append({"nome": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo = " ".join(soup.stripped_strings)
        return testo[:15000], allegati[:4]
    except Exception:
        return "", []

# -------------------------------------------------------------
# VALUTAZIONE AI RESILIENTE & MULTIMODALE
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    pdf_bytes, nome_pdf = scarica_primo_pdf(allegati)

    prompt = f"""
    Sei il Direttore Tecnico e Finanziario per i servizi energetici e di sostenibilità di Enertekno e Obiettivo Ambiente.
    Fonte: {fonte}
    Titolo: {titolo}
    Allegati rilevati: {json.dumps(allegati)}
    Testo estratto dalla pagina web:
    {testo}

    Istruzioni:
    Valuta se il documento rientra in:
    1. INCENTIVO IMPRESE/TERZIARIO: Transizione 5.0, transizione energetica, fotovoltaico aziendale, CER, Conto Termico, voucher camerali, delibere DGR regionali, bandi provinciali.
    2. INCENTIVO PRIVATI/CONDOMINI (es. bandi provinciali/comunali fotovoltaico e accumulo residenziale).
    3. SCENARIO/DECARBONIZZAZIONE: Direttive UE (Case Green, CBAM, CSRD), mercati energetici, delibere ARERA, comunicati MASE/MIMIT.

    Se NON pertinente, rispondi: {{"pertinente": false}}

    Regole di compilazione commerciale obbligatorie:
    - ateco_ammessi_esclusi: Specificare con precisione chi può partecipare e chi è escluso (es. 'Ammessi ATECO C (Manifatturiero) e H (Logistica). Esclusi ATECO A (Agricoltura) e K (Finanza)').
    - stima_payback_roi: Inserisci un calcolo parametrico concreto (es. 'Su investimento tipo da €80.000 (impianto 80 kWp), contributo a fondo perduto/credito di €32.000: rientro abbattuto da 5,5 a 2,7 anni').
    - urgenza_sportello: Definisci la modalità (es. 'Click-day a sportello (priorità cronologica)' o 'Graduatoria di merito').

    Smistamento canali:
    - Se bando per PRIVATI o CONDOMINI: compila SOLO le sezioni "INSTALLATORI" e "PROFESSIONISTI". Lascia vuote le altre.
    - Se per IMPRESE: compila "PMI", "INSTALLATORI", "PROFESSIONISTI".
    - Se per la PUBBLICA AMMINISTRAZIONE: compila "ENTI".

    Compila il JSON:
    {{
      "pertinente": true,
      "categoria": "INCENTIVO_IMPRESE" oppure "INCENTIVO_PRIVATI_CONDOMINI" oppure "DECARBONIZZAZIONE_SCENARIO",
      "rating": 4,
      "settori_coinvolti": "Manifattura, Terziario, Logistica, Alberghi",
      "hashtag": "#TransizioneEnergetica #Incentivi",
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara dell'opportunità",
          "ente": "Autorità o Fonte",
          "agevolazione_liquidita": "Entità contributo/credito",
          "ateco_ammessi_esclusi": "ATECO ammessi ed esclusi",
          "stima_payback_roi": "Simulazione ROI / Rientro economico",
          "urgenza_sportello": "Modalità di accesso (Click-day / Graduatoria)",
          "scadenza": "Scadenza bando",
          "azione_immediata": "Azione tecnica da compiere"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo per installatori",
          "ente": "Ente erogatore",
          "tecnologie_impianti": "Tecnologie ammesse (kWp, batterie kWh)",
          "stato_piattaforma": "Iter portale / modulistica",
          "leva_commerciale": "Argomento pratico per chiudere cantieri",
          "scadenza": "Scadenza o esaurimento fondi"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo normativo e requisiti tecnici",
          "ente": "Autorità",
          "norma_riferimento": "Quadro normativo o delibera",
          "asseverazioni_dnsh": "Parametri tecnici, conformità, perizie necessarie",
          "cumulabilita": "Cumulabilità",
          "scadenza": "Termini operativi"
        }},
        "ENTI": {{
          "titolo": "Titolo per la PA",
          "ente": "Ente",
          "dotazione_copertura": "Fondo stanziato",
          "spese_ammissibili": "Interventi ammissibili",
          "ruolo_rup": "Indicazioni per il RUP",
          "scadenza": "Scadenza"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome file", "url": "https://..."}}]
    }}
    """

    client = genai.Client(api_key=GEMINI_API_KEY)

    parti_contenuto = []
    if pdf_bytes:
        parti_contenuto.append(types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"))
        prompt += f"\n[Nota: è allegato il PDF originale '{nome_pdf}'. Analizzane con priorità le tabelle e i requisiti.]"
    parti_contenuto.append(prompt)

    for mod in MODELLI_DISPONIBILI:
        try:
            print(f"    [AI Multimodale] Analisi con {mod} (PDF presente: {pdf_bytes is not None})...")
            response = client.models.generate_content(
                model=mod,
                contents=parti_contenuto,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            raw_text = response.text.strip()
            time.sleep(14)
            return json.loads(raw_text)

        except Exception as e:
            err = str(e)
            if "RESOURCE_EXHAUSTED" in err and ("9h" in err or "quotaId" in err):
                print(f"    [Quota Giornaliera Esaurita su {mod}] Passaggio al modello di riserva...")
                continue
            elif "429" in err or "quota" in err.lower():
                print(f"    [429 Quota al minuto su {mod}] Attesa sblocco 45s...")
                time.sleep(45)
                try:
                    response = client.models.generate_content(
                        model=mod,
                        contents=parti_contenuto,
                        config=types.GenerateContentConfig(response_mime_type="application/json")
                    )
                    return json.loads(response.text.strip())
                except Exception:
                    continue
            else:
                print(f"    [Errore su {mod}] {e}")
                continue

    return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH CANALI TELEGRAM E ARCHIVIAZIONE
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    categoria = dati.get("categoria", "INCENTIVO_IMPRESE")
    rating = dati.get("rating", 3)
    stelle = "⭐" * max(1, min(5, int(rating)))
    settori = dati.get("settori_coinvolti", "Territoriale")
    hashtag = dati.get("hashtag", "#TransizioneEnergetica")
    allegati = dati.get("documenti_utili", [])

    allegati_str = ""
    if allegati:
        allegati_str = "\n📎 *Documenti allegati:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n" for doc in allegati
        )

    testata_oa = "SPORTELLO TRANSIZIONE & SOSTENIBILITÀ" if categoria == "DECARBONIZZAZIONE_SCENARIO" else "NOTA INFORMATIVA INCENTIVI"
    testata_ek = "OSSERVATORIO TRANSIZIONE & MERCATI" if categoria == "DECARBONIZZAZIONE_SCENARIO" else "OPPORTUNITÀ INCENTIVI PER PMI & TERZIARIO"

    # 1A. CANALE DIRETTO ENERTEKNO - PMI
    if "PMI" in schede and CANALI.get("PMI_ENERTEKNO"):
        s = schede["PMI"]
        msg_enertekno = (
            f"💼 *{testata_ek}*\n"
            f"Rilevanza Strategica: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏭 *Target & ATECO:* {s.get('ateco_ammessi_esclusi', settori)}\n"
            f"🏛 *Fonte:* {s.get('ente')} ({fonte_originale})\n"
            f"💰 *Agevolazione:* {s.get('agevolazione_liquidita')}\n"
            f"📈 *Simulazione ROI / Rientro:* {s.get('stima_payback_roi', 'Verifica su baseline aziendale')}\n"
            f"⏱ *Accesso Sportello:* {s.get('urgenza_sportello', 'Apertura ordinaria')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"🎯 *Cosa fare subito:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa_ek = quote(f"Salve Enertekno, vorrei richiedere un approfondimento su: {s.get('titolo')}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Supporto Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}],
                [{"text": "📄 Scheda Ufficiale & Fonte", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_enertekno, reply_markup=tastiera_ek)
        salva_scheda_archivio(url_fonte + "_PMI", s.get('titolo'), "PMI", msg_enertekno)

    # 1B. CANALE OBIETTIVO AMBIENTE
    if "PMI" in schede and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        msg_obiettivo = (
            f"🏢 *OBIETTIVO AMBIENTE | {testata_oa}*\n"
            f"*Dipartimento Sostenibilità & Transizione Energetica*\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità / Ente:* {s.get('ente')}\n"
            f"🏭 *Perimetro Ammissibile:* {s.get('ateco_ammessi_esclusi', settori)}\n"
            f"💶 *Forma agevolativa:* {s.get('agevolazione_liquidita')}\n"
            f"📈 *Impatto Economico Stimato:* {s.get('stima_payback_roi', 'Calcolato su diagnosi energetica')}\n"
            f"⏱ *Termini e Modalità:* {s.get('urgenza_sportello', 'A sportello')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"⚖️ *Indicazione operativa per l'impresa:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag} #ObiettivoAmbiente #Decarbonizzazione #TransizioneEnergetica"
        )
        testo_wa_oa = quote(f"Salve, vi contatto tramite lo Sportello Energia di Obiettivo Ambiente in merito a: {s.get('titolo')}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Desk Energia", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}],
                [{"text": "📄 Documentazione & Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_obiettivo, reply_markup=tastiera_oa)

    # 2. INSTALLATORI
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        msg = (
            f"🔧 *RADAR TECNICO & CANTIERI*\n"
            f"Opportunità commerciale: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Ente:* {s.get('ente')} ({fonte_originale})\n"
            f"⚙️ *Tecnologie ammesse / impattate:* {s.get('tecnologie_impianti')}\n"
            f"🖥 *Stato Portale / Quadro Tecnico:* {s.get('stato_piattaforma')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"💼 *Leva per contratti:* {s.get('leva_commerciale')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, ho cantieri/clienti per: {s.get('titolo')}. Vorrei supporto.")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Supporto Pratiche su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Scheda Tecnica Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["INSTALLATORI"], msg, reply_markup=tastiera)
        salva_scheda_archivio(url_fonte + "_INST", s.get('titolo'), "INSTALLATORI", msg)

    # 3. PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg = (
            f"📐 *ANALISI NORMATIVA & ASSEVERAZIONI*\n"
            f"Rilevanza tecnica: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità:* {s.get('ente')} ({fonte_originale})\n"
            f"⚖️ *Quadro normativo:* {s.get('norma_riferimento')}\n"
            f"📑 *Parametri tecnici, DNSH & ESG:* {s.get('asseverazioni_dnsh')}\n"
            f"🔄 *Applicabilità / Cumulabilità:* {s.get('cumulabilita')}\n"
            f"⏳ *Termini:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, vorrei approfondire la conformità per: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Collabora con Enertekno", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Testo Normativo Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PROFESSIONISTI"], msg, reply_markup=tastiera)

    # 4. ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        msg = (
            f"🏛 *FONDI & TRANSIZIONE PER LA PA*\n"
            f"Indice priorità: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Istituzione:* {s.get('ente')}\n"
            f"💶 *Copertura finanziaria:* {s.get('dotazione_copertura')}\n"
            f"📋 *Interventi ammissibili:* {s.get('spese_ammissibili')}\n"
            f"⏱ *Indicazioni operative RUP:*\n{s.get('ruolo_rup')}\n"
            f"⏳ *Scadenza candidature:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, siamo un Ente locale e chiediamo assistenza RUP per: {s.get('titolo')}")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Assistenza RUP su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Bando e Modulistica", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["ENTI"], msg, reply_markup=tastiera)

# -------------------------------------------------------------
# PUBBLICAZIONE DEL FOCUS SETTIMANALE AUTOMATICO
# -------------------------------------------------------------
def esegui_focus_settimanale():
    print("\n[VERIFICA SETTIMANALE] Nessuna notifica recente. Ricerca focus da pubblicare...")
    
    focus_scelto = None
    for f in FOCUS_SETTIMANALI:
        if not elemento_gia_notificato(f["chiave"]):
            focus_scelto = f
            break
            
    if not focus_scelto:
        focus_scelto = random.choice(FOCUS_SETTIMANALI)

    print(f"  -> Attivazione Rubrica Focus: {focus_scelto['titolo']}")

    if CANALI.get("OBIETTIVO_AMBIENTE"):
        msg_oa = (
            f"🏢 *OBIETTIVO AMBIENTE | FOCUS TECNICO SETTIMANALE*\n"
            f"*Dipartimento Sostenibilità & Transizione Energetica*\n\n"
            f"📌 *{focus_scelto['titolo']}*\n"
            f"🏛 *Ente di Riferimento:* {focus_scelto['ente']}\n"
            f"🏭 *Comparti Target:* {focus_scelto['settori']}\n"
            f"💶 *Forma Agevolativa:* {focus_scelto['agevolazione']}\n"
            f"📋 *Requisiti Tecnici:* {focus_scelto['requisiti']}\n"
            f"⏳ *Stato Misura:* {focus_scelto['scadenza']}\n\n"
            f"💡 *Indicazione Operativa per l'Azienda:*\n{focus_scelto['azione']}\n\n"
            f"⚖️ *Supporto Obiettivo Ambiente:*\n{focus_scelto['nota_oa']}\n\n"
            f"#ObiettivoAmbiente #FocusEnergia #TransizioneEnergetica"
        )
        testo_wa = quote(f"Salve, vi contatto tramite Obiettivo Ambiente per approfondire il Focus: {focus_scelto['titolo']}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Gratuito", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    if CANALI.get("PMI_ENERTEKNO"):
        msg_ek = (
            f"💼 *ENERTEKNO | FOCUS OPERATIVO DELLA SETTIMANA*\n"
            f"Analisi di convenienza per le imprese:\n\n"
            f"📌 *{focus_scelto['titolo']}*\n"
            f"🏛 *Ente:* {focus_scelto['ente']}\n"
            f"🏭 *Target:* {focus_scelto['settori']}\n"
            f"💰 *Agevolazione:* {focus_scelto['agevolazione']}\n"
            f"🏢 *Condizioni di accesso:* {focus_scelto['requisiti']}\n\n"
            f"🎯 *Cosa fare subito:*\n{focus_scelto['azione']}\n\n"
            f"#Enertekno #FocusPMI #TransizioneEnergetica"
        )
        testo_wa_ek = quote(f"Salve Enertekno, vorrei richiedere uno studio di fattibilità per: {focus_scelto['titolo']}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Studio di Fattibilità", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_ek, reply_markup=tastiera_ek)

    registra_elemento(focus_scelto["chiave"], tipologia='focus_settimanale')
    print("  -> Focus settimanale inviato con successo.")

# -------------------------------------------------------------
# AVVIO OPERATIVO COMPLETO
# -------------------------------------------------------------
def avvia_agente():
    print("=== AVVIO MONITORAGGIO MULTI-CANALE ENERTEKNO ===")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente.")
        return

    init_db()

    # 1. ELABORAZIONE COMANDI RICEVUTI SUL BOT TELEGRAM (/cerca, /focus, /help)
    elabora_comandi_telegram_in_arrivo()

    # 2. CONTROLLO RICORRENZE CELEBRATIVE
    pubblicata_ricorrenza = verifica_e_invia_ricorrenza()

    # 3. SCANSIONE WEB, RSS & AGGREGATORI NAZIONALI + SALE STAMPA & BUR
    voci = estrai_novita_fonti()
    print(f"\nScansione completata: trovati {len(voci)} elementi complessivi.\n")

    conteggio_inviati = 1 if pubblicata_ricorrenza else 0
    chiamate_ai_effettuate = 0
    MAX_CHIAMATE_AI = 6  
    TARGET_INVII = 2     

    for idx, voce in enumerate(voci, start=1):
        if conteggio_inviati >= TARGET_INVII or chiamate_ai_effettuate >= MAX_CHIAMATE_AI:
            print(f"\n[Completamento ciclo] Inviate {conteggio_inviati} schede, eseguite {chiamate_ai_effettuate} chiamate AI.")
            break

        id_elemento = voce["id"]
        titolo_sintetico = voce["titolo"][:42].strip()

        if elemento_gia_notificato(id_elemento):
            print(f"[{idx:02d}/{len(voci)}] [GIÀ NOTIFICATO] {titolo_sintetico}...")
            continue

        testo, allegati = analizza_pagina(voce["link"])
        if len(testo) < 80:
            print(f"[{idx:02d}/{len(voci)}] [TESTO INSUFFICIENTE] {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        if not ha_attinenza_energetica(voce["titolo"], testo):
            print(f"[{idx:02d}/{len(voci)}] [FUORI TARGET] {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        print(f"\n[{idx:02d}/{len(voci)}] >>> [ANALISI MULTIMODALE AI AVVIATA] {titolo_sintetico}...")
        chiamate_ai_effettuate += 1
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Inoltro schede per i target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati += 1
            registra_elemento(id_elemento, tipologia='notizia_o_bando')
        else:
            print("  -> Valutato dall'AI come non pertinente.")
            registra_elemento(id_elemento, tipologia='non_pertinente')

    # 4. CONTROLLO FALLBACK SETTIMANALE
    if conteggio_inviati == 0:
        invii_recenti = notifiche_inviate_ultimi_giorni(giorni=7)
        print(f"\nVerifica attività: {invii_recenti} notifiche inviate negli ultimi 7 giorni.")
        if invii_recenti == 0:
            esegui_focus_settimanale()
            conteggio_inviati += 1

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
