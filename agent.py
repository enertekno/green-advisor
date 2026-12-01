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
    "INSTALLATORI": "-1004405148343",           # Installatori Tech (Conto Termico & Agevolazioni)
    "PROFESSIONISTI": "-1004334924733",         # Professionisti & Consulenti
    "ENTI": "-1004352243891"                    # Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Modelli ufficiali validi e supportati
MODELLI_DISPONIBILI = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite"
]

MAX_NOTIFICHE_GIORNALIERE = 3  # Max 3 notifiche al giorno (08:30, 12:00, 17:30)

# -------------------------------------------------------------
# PRE-FILTRI TEMATICI STRETTI & BLACKLIST INFRASTRUTTURE
# -------------------------------------------------------------
PAROLE_CORE_ENERGIA = [
    "efficienza energetica", "transizione energetica", "bess",
    "fotovolt", "pompa di calore", "pompe di calore", "conto termico",
    "processi produttivi", "processo produttivo", "diagnosi energetica",
    "accumulo", "batterie", "storage", "transizione 5.0", "cer",
    "comunità energet", "cogeneraz", "recupero termico", "inverter",
    "bems", "auditing energetico", "uni cei en 16247", "ecobonus",
    "detrazioni fiscali", "detrazione", "rinnovabil"
]

PAROLE_CONTESTO_NORMATIVO = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "legge di bilancio", "manovra", "voucher", "cciaa", "camera di commercio",
    "circolare", "regole operative", "portaltermico", "gse", "enea",
    "arera", "norma cei", "norma uni", "delibera", "dgr", "scadenza",
    "fondi", "piattaforma", "mase", "mimit", "impianti"
]

# Esclusione tassativa di infrastrutture pubbliche e argomenti fuori target
PAROLE_ESCLUSIONE = [
    "infrastruttur", "autostrad", "ferrovi", "stradal", "ponte", "viadotto",
    "porto", "aeroporto", "trasporto pubblico", "metropolitana", "ciclovia",
    "fogna", "fognatur", "acquedotto", "dissesto idrogeologico", "lavori stradali",
    "asfaltatura", "rotatoria", "galleria", "viabilità", "edilizia scolastica",
    "marchi+", "disegni+", "brevetti+", "startup innovativa", "voucher connettività",
    "borse di studio", "concorso pubblico", "assunzione", "graduatoria personale"
]

# -------------------------------------------------------------
# SCHEDE PROCEDURALI CONTO TERMICO & BESS (COMANDO /contotermico)
# -------------------------------------------------------------
GUIDE_CONTO_TERMICO_INSTALLATORI = [
    {
        "titolo": "CONTO TERMICO 3.0 | ABBINAMENTO FOTOVOLTAICO + BESS + POMPA DI CALORE",
        "procedura": "Nel Conto Termico 3.0 (Titolo II.H), fotovoltaico e batterie di accumulo (BESS) sono incentivabili SOLO se installati congiuntamente alla sostituzione dell'impianto termico con pompa di calore elettrica.",
        "adempimenti": "1. Sostituzione generatore esistente (no nuova installazione).\n2. Progetto/relazione tecnica e rispetto requisiti Ecodesign UNI EN 14825.\n3. Invio pratica su Portaltermico 3.0 entro 60 giorni dalla fine lavori.",
        "gancio_consulenza": "Stai preparando un preventivo combinato Pompa di Calore + Fotovoltaico/BESS? Verifica prima con Enertekno i massimali di spesa e i requisiti tecnici per non perdere l'incentivo GSE."
    },
    {
        "titolo": "CONTO TERMICO 3.0 | INTERVENTI SU AZIENDE E TERZIARIO (OBBLIGO DIAGNOSI & APE)",
        "procedura": "Per le imprese e gli edifici del settore terziario (alberghi, uffici, capannoni, negozi), l'accesso agli incentivi di efficienza energetica (Titolo II) richiede adempimenti energetici preliminari.",
        "adempimenti": "1. Diagnosi Energetica redatta da EGE certificato o ESCO (D.Lgs. 102/14).\n2. APE ante-operam e APE post-operam che dimostrino la riduzione del fabbisogno di energia primaria.\n3. Non cumulabilità con altre detrazioni fiscali nazionali (es. Ecobonus).",
        "gancio_consulenza": "Hai un cliente business che vuole riqualificare la centrale termica? Enertekno redige Diagnosi Energetica, APE ante/post e gestisce l'intera pratica GSE."
    },
    {
        "titolo": "CONTO TERMICO 3.0 | CHECKLIST CANTIERE E CATALOGO APPARECCHI GSE",
        "procedura": "Per impianti fino a 35 kW si accede alla procedura semplificata se la macchina è nel Catalogo Apparecchi Pre-qualificati GSE. Sopra i 35 kW serve documentazione completa del costruttore.",
        "adempimenti": "1. Obbligo di messa a punto e bilanciamento del sistema di distribuzione.\n2. Installazione valvole termostatiche modulanti su tutti i corpi scaldanti.\n3. Contabilizzazione del calore negli impianti centralizzati e foto georeferenziate pre/post opera.",
        "gancio_consulenza": "Evita sospensioni o rigetti sul Portaltermico: affidati al Desk Tecnico Enertekno per il controllo documentale prima dell'avvio cantiere."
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

def notifiche_inviate_oggi():
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    inizio_giornata = datetime.now().strftime('%Y-%m-%d 00:00:00')
    c.execute("""
        SELECT COUNT(*) FROM elementi_notificati 
        WHERE data_inserimento >= ? 
          AND tipologia = 'notizia_o_bando'
    """, (inizio_giornata,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio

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
            print(f"    [Telegram] Fallback testo normale su {chat_id} (Status: {r2.status_code})")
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
                    "⚡ *DESK ENERGETICO ENERTEKNO & OBIETTIVO AMBIENTE*\n\n"
                    "Comandi disponibili:\n"
                    "🔍 `/cerca <parola>` : cerca bandi e misure archiviate (es. `/cerca bess`, `/cerca conto termico`)\n"
                    "🔧 `/contotermico` : checklist procedure e adempimenti Conto Termico 3.0 per installatori\n"
                    "📞 `/contatti` : recapiti diretti per consulenza su pratiche GSE/ENEA e diagnosi"
                )
                invia_telegram(chat_id, guida)

            elif testo.startswith("/cerca"):
                termine = testo.replace("/cerca", "").strip()
                if not termine:
                    invia_telegram(chat_id, "⚠️ Indica cosa cercare. Esempio: `/cerca pompe di calore`")
                else:
                    risultati = cerca_archivio(termine, limite=2)
                    if not risultati:
                        invia_telegram(chat_id, f"Nessuna scheda trovata per: *{termine}*.")
                    else:
                        for _, corpo in risultati:
                            invia_telegram(chat_id, f"{corpo[:1200]}")

            elif testo.startswith("/contotermico"):
                g = random.choice(GUIDE_CONTO_TERMICO_INSTALLATORI)
                scheda_ct = (
                    f"🔧 *{g['titolo']}*\n\n"
                    f"📋 *Regola operativa:*\n{g['procedura']}\n\n"
                    f"✅ *Adempimenti obbligatori:*\n{g['adempimenti']}\n\n"
                    f"💼 *Consulenza Enertekno:*\n{g['gancio_consulenza']}"
                )
                testo_wa = quote(f"Salve Enertekno, vorrei supporto tecnico su una pratica Conto Termico: {g['titolo']}")
                tastiera = {
                    "inline_keyboard": [
                        [{"text": "💬 Richiedi Consulenza Pratica GSE", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}]
                    ]
                }
                invia_telegram(chat_id, scheda_ct, reply_markup=tastiera)

            elif testo.startswith("/contatti"):
                recapito = (
                    "📞 *DESK TECNICO ENERTEKNO & OBIETTIVO AMBIENTE*\n\n"
                    f"💬 WhatsApp Consulenza Pratiche: +{WHATSAPP_NUMERO}\n"
                    "✉️ Email: desk@enertekno.it | sostenibilita@obiettivoambiente.com"
                )
                invia_telegram(chat_id, recapito)

        scrivi_stato_bot("last_telegram_update_id", max_id)
    except Exception:
        pass

# -------------------------------------------------------------
# PRE-FILTRO LOCALE STRETTO
# -------------------------------------------------------------
def ha_attinenza_stretta(titolo, testo):
    contenuto = (titolo + " " + testo).lower()

    if any(esclusa in contenuto for esclusa in PAROLE_ESCLUSIONE):
        return False

    ha_tema_core = any(core in contenuto for core in PAROLE_CORE_ENERGIA)
    if not ha_tema_core:
        return False

    ha_contesto = any(ctx in contenuto for ctx in PAROLE_CONTESTO_NORMATIVO)
    return ha_contesto

# -------------------------------------------------------------
# RACCOLTA FONTI MAPPATE
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        {"url": "https://www.gse.it/servizi-per-te/efficienza-energetica/conto-termico", "fonte": "GSE - Conto Termico"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Regole Operative"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Decreti Energia"},
        {"url": "https://www.mimit.gov.it/it/notizie-stampa", "fonte": "MIMIT - Incentivi & Transizione Imprese"},
        {"url": "https://www.arera.it/atti-e-provvedimenti/delibere", "fonte": "ARERA - Normativa Tecnica & Reti"},
        {"url": "https://www.incentivi.gov.it/it/catalogo", "fonte": "Incentivi.gov.it - Catalogo Nazionale"},
        {"url": "https://www.unioncamere.gov.it/comunicazione/primo-piano", "fonte": "Unioncamere - Bandi Voucher CCIAA"},
        {"url": "https://bur.regione.veneto.it/", "fonte": "BUR Regione Veneto"},
        {"url": "https://consultazioneburl.servizirl.it/", "fonte": "BURL Regione Lombardia"},
        {"url": "https://bur.regione.emilia-romagna.it/", "fonte": "BURERT Emilia-Romagna"},
        {"url": "https://www.provincia.treviso.it/index.php/it/bandi-concorsi-e-avvisi/bandi-di-gara", "fonte": "Provincia di Treviso - Bandi"},
        {"url": "https://www.tb.camcom.gov.it/bandi-e-contributi/", "fonte": "CCIAA Treviso-Belluno"},
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Bandi"},
        {"url": "https://bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Bandi"}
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

                if any(ex in stringa_controllo for ex in PAROLE_ESCLUSIONE):
                    continue

                if len(testo) > 12 and any(k in stringa_controllo for k in [
                    'efficienza energetica', 'transizione energetica', 'bess',
                    'fotovolt', 'pompa di calore', 'pompe di calore', 'conto termico',
                    'accumulo', 'batterie', 'transizione 5.0', 'cer', 'diagnosi energetica',
                    'legge di bilancio', 'manovra', 'bando', 'contribut', 'voucher', 'incentiv'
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
                    if trovati >= 8:
                        break
        except Exception:
            pass

    feed_rss = [
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News Operative"},
        {"url": "https://www.enea.it/it/stampa/news/RSS", "fonte": "ENEA - Efficienza Energetica"},
        {"url": "https://www.mef.gov.it/rss.xml", "fonte": "MEF - Legge di Bilancio & Fisco"},
        {"url": "https://www.qualenergia.it/feed/", "fonte": "QualEnergia - Normativa & Mercato"},
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"}
    ]

    for feed in feed_rss:
        try:
            dati = feedparser.parse(feed['url'])
            for voce in dati.entries[:6]:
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
# DOWNLOAD PDF ED ESTRAZIONE PAGINA
# -------------------------------------------------------------
def scarica_primo_pdf(allegati, max_bytes=3*1024*1024):
    for doc in allegati:
        url_file = doc.get("url", "")
        if url_file.lower().endswith(".pdf") or "pdf" in url_file.lower():
            try:
                r = requests.get(url_file, headers={'User-Agent': 'Mozilla/5.0'}, stream=True, timeout=10)
                if r.status_code == 200:
                    contenuto = bytearray()
                    for chunk in r.iter_content(chunk_size=65536):
                        contenuto.extend(chunk)
                        if len(contenuto) > max_bytes:
                            break
                    return bytes(contenuto), doc.get("nome", "Disciplinare")
            except Exception:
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
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'guida', 'faq', 'disciplinare']):
                if href.startswith('/'):
                    href = urljoin(url, href)
                allegati.append({"nome": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo = " ".join(soup.stripped_strings)
        return testo[:12000], allegati[:3]
    except Exception:
        return "", []

# -------------------------------------------------------------
# VALUTAZIONE AI RIGOROSA CON DIAGNOSTICA ERRORI ESPLICITA
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    pdf_bytes, nome_pdf = scarica_primo_pdf(allegati)

    prompt = f"""
    Sei il Direttore Tecnico e Commerciale di Enertekno e Obiettivo Ambiente.
    Devi filtrare le notizie e tradurre quelle rilevanti in schede chiare e dirette.

    Fonte: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    CRITERI DI AMMISSIONE (SE NON RIENTRA QUI, RISPONDI {{"pertinente": false}}):
    1. TEMI AMMESSI:
       - Efficienza energetica (inclusa efficienza energetica nei processi produttivi / industriali).
       - Transizione energetica (Transizione 5.0, CER).
       - BESS (sistemi di accumulo elettrochimico / batterie).
       - Fotovoltaico e Pompe di calore.
       - Conto Termico (2.0 / 3.0) e relative procedure/adempimenti GSE.
       - Bandi, incentivi e normative tecniche di riferimento (CEI, UNI, GSE, ENEA, ARERA).
       - Legge di Bilancio / Manovra: SOLO nella parte dedicata agli aiuti/detrazioni/incentivi alle imprese e ai cittadini/famiglie in materia di efficienza energetica, transizione energetica, pompe di calore, fotovoltaico, BESS.
    2. ESCLUSIONE ASSOLUTA (pertinente: false):
       - Infrastrutture pubbliche (strade, ponti, ferrovie, porti, aeroporti, dighe, acquedotti, trasporto pubblico, lavori stradali).
       - Cronaca o geopolitica priva di impatti su impianti, norme tecniche o agevolazioni.

    REGOLE DI STILE E CANALE INSTALLATORI:
    - Linguaggio chiaro, zero burocratese.
    - Se è una bozza di Legge di Bilancio / DDL non ancora approvato in via definitiva, imposta categoria = "ANTICIPAZIONE_MANOVRA".
    - SPECIFICO PER IL CANALE "INSTALLATORI":
      Focus massimo su procedure, vincoli tecnici e adempimenti pratici (es. Portaltermico GSE, 60 giorni fine lavori, catalogo apparecchi, obbligo abbinamento FV+BESS a pompa di calore nel Conto Termico 3.0, diagnosi/APE, pratiche ENEA) formulati per spingere l'installatore a chiedere consulenza tecnica a Enertekno.

    Smistamento target:
    - Se bando/incentivo solo per PRIVATI o FAMIGLIE (no imprese): compila SOLO "INSTALLATORI" e "PROFESSIONISTI".
    - Se per IMPRESE / PROCESSI PRODUTTIVI / MANOVRA / CONTO TERMICO: compila "PMI", "INSTALLATORI", "PROFESSIONISTI".
    - Se specificatamente per PA (escluso infrastrutture pubbliche): compila "ENTI".

    Compila il JSON:
    {{
      "pertinente": true,
      "categoria": "ANTICIPAZIONE_MANOVRA" oppure "INCENTIVO_IMPRESE" oppure "INCENTIVO_PRIVATI_FAMIGLIE" oppure "PROCEDURA_CONTO_TERMICO_NORMATIVA",
      "titolo_efficace": "TITOLO BREVE IN MAIUSCOLO CON TEMA E VANTAGGIO",
      "schede": {{
        "PMI": {{
          "sintesi_vantaggio": "Cosa prevede l'incentivo o la norma in modo chiaro",
          "esempio_rientro": "Impatto economico stimato o risparmio sui costi energetici",
          "chi_accede_in_chiaro": "Chi può accedere (imprese, processi produttivi, famiglie, ecc.)",
          "come_funziona_sportello": "Modalità di accesso e scadenza",
          "cosa_fare_ora": "Passo pratico da fare subito"
        }},
        "INSTALLATORI": {{
          "opportunita_cantieri": "Tecnologie coinvolte (Pompe di calore, Fotovoltaico, BESS, ecc.) e vantaggi per il cliente",
          "procedure_adempimenti_ct": "Dettaglio pratico su procedure, vincoli tecnici e adempimenti (es. Portaltermico GSE, tempistiche 60gg, asseverazioni, diagnosi/APE, requisiti tecnici) per non perdere l'agevolazione",
          "leva_consulenza": "Perché conviene affidare la pratica a Enertekno prima di chiudere il preventivo col cliente",
          "scadenza": "Termini operativi"
        }},
        "PROFESSIONISTI": {{
          "quadro_normativo": "Riferimento normativo tecnico (Decreto, Regole GSE, Delibera ARERA, Norma CEI/UNI)",
          "perizie_asseverazioni": "Requisiti di diagnosi energetica, APE, asseverazioni e calcolo risparmi",
          "cumulo_incentivi": "Regole di cumulabilità o incompatibilità",
          "scadenza": "Scadenze"
        }},
        "ENTI": {{
          "opportunita_pa": "Incentivo per efficienza energetica edifici pubblici",
          "azione_rup": "Adempimenti per l'Ufficio Tecnico",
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
        prompt += f"\n[Nota: analizza con priorità i requisiti tecnici del PDF '{nome_pdf}']"
    parti_contenuto.append(prompt)

    for mod in MODELLI_DISPONIBILI:
        try:
            print(f"    [AI] Valutazione con {mod}...")
            response = client.models.generate_content(
                model=mod,
