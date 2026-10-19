import os
import re
import time
import json
import sqlite3
import random
import requests
import feedparser
from bs4 import BeautifulSoup
from urllib.parse import quote, urlparse, urlunparse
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
# PRE-FILTRI A DOPPIO LIVELLO (BANDI, CCIAA, FAQ, BILANCIO)
# -------------------------------------------------------------
PAROLE_FINANZA = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "bilancio", "manovra", "dpb", "voucher", "cciaa", "camera di commercio",
    "interpello", "faq", "circolare", "chiariment", "vademecum"
]

PAROLE_ENERGIA = [
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "comunità energet", "cer", "5.0", "decarbonizz", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica",
    "conto termico", "terziario", "climatizzaz", "cogeneraz", "ecobonus", "enea"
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
        "requisiti": "Riduzione consumi $\\ge 3\\%$ per stabilimento o $\\ge 5\\%$ per processo con perizia EGE",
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
        "agevolazione": "Tariffa incentivante ventennale sull'energia condivisa + contributo PNRR fino al 40% (comuni < 5k ab.)",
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
    
    # 1. Crea la tabella se non esiste
    c.execute("""
        CREATE TABLE IF NOT EXISTS elementi_notificati (
            id TEXT PRIMARY KEY,
            data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            tipologia TEXT DEFAULT 'bando'
        )
    """)
    
    # 2. Migrazione dinamica: verifica se esiste la colonna tipologia
    c.execute("PRAGMA table_info(elementi_notificati)")
    colonne = [col[1] for col in c.fetchall()]
    if 'tipologia' not in colonne:
        print("  [Database] Aggiornamento schema in corso: aggiunta colonna 'tipologia'...")
        c.execute("ALTER TABLE elementi_notificati ADD COLUMN tipologia TEXT DEFAULT 'bando'")
        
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

def notifiche_inviate_ultimi_giorni(giorni=7):
    """Conta quante notifiche reali sono state inviate negli ultimi N giorni."""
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
            print(f"    [Telegram OK] Notifica recapitata su {chat_id}")
    except Exception as e:
        print(f"    [Telegram ERRORE] {e}")

# -------------------------------------------------------------
# PRE-FILTRO LOCALE SELETTIVO
# -------------------------------------------------------------
def ha_attinenza_energetica(titolo, testo):
    contenuto = (titolo + " " + testo).lower()
    
    if any(esclusa in contenuto for esclusa in PAROLE_ESCLUSIONE):
        return False
        
    ha_finanza = any(pf in contenuto for pf in PAROLE_FINANZA)
    ha_energia = any(pe in contenuto for pe in PAROLE_ENERGIA)
    
    return ha_finanza and ha_energia

# -------------------------------------------------------------
# RACCOLTA FONTI (BANDI, CCIAA, FAQ GSE, ENEA, MEF)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Chiarimenti"},
        {"url": "https://www.unioncamere.gov.it/comunicazione/primo-piano", "fonte": "Unioncamere - Bandi Voucher"},
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Bandi"},
        {"url": "https://bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Bandi"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Avvisi"},
        {"url": "https://www.mit.gov.it/comunicazione/news", "fonte": "MIT - News"}
    ]

    for sito in siti_prioritari:
        try:
            r = requests.get(sito['url'], headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
            soup = BeautifulSoup(r.text, 'html.parser')
            trovati = 0
            for a in soup.find_all('a', href=True):
                href = a['href']
                testo = a.get_text(strip=True)
                if len(testo) > 20 and any(k in href.lower() for k in ['bando', 'news', 'avviso', 'contribut', 'transizione', 'efficienza', 'voucher', 'faq', 'circolare']):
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
        {"url": "https://www.enea.it/it/stampa/news/RSS", "fonte": "ENEA - Efficienza Energetica"},
        {"url": "https://www.mef.gov.it/rss.xml", "fonte": "MEF - Bilancio & Fisco"},
        {"url": "https://www.governo.it/it/feed-rss-notizie.xml", "fonte": "Governo - Comunicati Ufficiali"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea"},
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"}
    ]

    for feed in feed_rss:
        try:
            dati = feedparser.parse(feed['url'])
            for voce in dati.entries[:3]:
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
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=12)
        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for a in soup.find_all('a', href=True):
            href = a['href']
            label = a.get_text(strip=True)
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'guida', 'faq']):
                if href.startswith('/'):
                    from urllib.parse import urljoin
                    href = urljoin(url, href)
                allegati.append({"nome": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo = " ".join(soup.stripped_strings)
        return testo[:15000], allegati[:4]
    except Exception:
        return "", []

# -------------------------------------------------------------
# VALUTAZIONE AI RESILIENTE
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei il Direttore Tecnico e Finanziario per i servizi energetici di Enertekno e Obiettivo Ambiente.
    Fonte: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    Istruzioni:
    Valuta se riguarda: efficienza energetica, FER, Transizione 5.0, crediti d'imposta energia, CER, Conto Termico, voucher CCIAA, circolari/FAQ interpretative GSE/ENEA, Documento Programmatico Bilancio (DPB) o Manovra.
    Se NON pertinente ad agevolazioni, norme tecniche o incentivi energetici per aziende/PA, rispondi: {{"pertinente": false}}

    Se PERTINENTE, compila i target realmente interessati (tra PMI, INSTALLATORI, PROFESSIONISTI, ENTI):
    {{
      "pertinente": true,
      "rating": 4,
      "settori_coinvolti": "Manifattura, Terziario, Logistica, Alberghi",
      "hashtag": "#TransizioneEcologica #IncentiviImprese",
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara dell'opportunità o chiarimento",
          "ente": "Ente erogatore",
          "agevolazione_liquidita": "Entità contributo/credito o portata della circolare",
          "requisiti_accesso": "Requisiti di accesso e settori ammessi",
          "scadenza": "Scadenza bando o applicabilità",
          "azione_immediata": "Azione consigliata per l'azienda"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo",
          "ente": "Ente",
          "tecnologie_impianti": "Tecnologie ammesse",
          "stato_piattaforma": "Iter/Portale",
          "leva_commerciale": "Argomento per chiudere contratti",
          "scadenza": "Scadenza"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo normativo (es. Circolare/Legge/FAQ)",
          "ente": "Autorità",
          "norma_riferimento": "Quadro normativo",
          "asseverazioni_dnsh": "Parametri e perizie necessarie",
          "cumulabilita": "Cumulabilità",
          "scadenza": "Termini operativi"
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

    for mod in MODELLI_DISPONIBILI:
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
            if "RESOURCE_EXHAUSTED" in err and ("9h" in err or "quotaId" in err):
                print(f"    [Quota Giornaliera Esaurita su {mod}] Passaggio immediato al modello di riserva...")
                continue
            elif "429" in err or "quota" in err.lower():
                print(f"    [429 Quota al minuto su {mod}] Attesa sblocco 45s...")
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
                except Exception:
                    print(f"    [Retry fallito su {mod}] Passaggio al modello successivo...")
                    continue
            elif "503" in err or "high demand" in err.lower():
                print(f"    [503 Sovraccarico su {mod}] Attesa 10s e passaggio al modello successivo...")
                time.sleep(10)
                continue
            else:
                print(f"    [Errore su {mod}] {e}")
                time.sleep(5)
                continue

    return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH CANALI TELEGRAM
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    rating = dati.get("rating", 3)
    stelle = "⭐" * max(1, min(5, int(rating)))
    settori = dati.get("settori_coinvolti", "PMI, Industria, Terziario")
    hashtag = dati.get("hashtag", "#TransizioneEcologica")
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
        testo_wa_ek = quote(f"Salve Enertekno, vorrei richiedere un pre-screening sul provvedimento: {s.get('titolo')}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Enertekno", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}],
                [{"text": "📄 Scheda Ufficiale & Fonte", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_enertekno, reply_markup=tastiera_ek)

    # 1B. CANALE OBIETTIVO AMBIENTE (CIRCOLARE TECNICA)
    if "PMI" in schede and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        msg_obiettivo = (
            f"🏢 *OBIETTIVO AMBIENTE | NOTA INFORMATIVA*\n"
            f"*Dipartimento Sostenibilità & Transizione Energetica*\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità:* {s.get('ente')}\n"
            f"🏭 *Comparti ammessi:* {settori}\n"
            f"💶 *Forma agevolativa:* {s.get('agevolazione_liquidita')}\n"
            f"📋 *Requisiti di accesso:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Termini presentazione:* {s.get('scadenza')}\n\n"
            f"⚖️ *Indicazione operativa per l'impresa:*\n{s.get('azione_immediata')}\n"
            f"{allegati_str}\n"
            f"{hashtag} #ObiettivoAmbiente #FinanzaAgevolata"
        )
        testo_wa_oa = quote(f"Salve, vi contatto tramite lo Sportello Energia di Obiettivo Ambiente in merito a: {s.get('titolo')}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Supporto Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}],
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
            f"🏛 *Ente:* {s.get('ente')}\n"
            f"⚙️ *Tecnologie ammesse:* {s.get('tecnologie_impianti')}\n"
            f"🖥 *Stato Portale:* {s.get('stato_piattaforma')}\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n\n"
            f"💼 *Leva per chiudere contratti:*\n{s.get('leva_commerciale')}\n"
            f"{allegati_str}\n"
            f"{hashtag}"
        )
        testo_wa = quote(f"Salve Enertekno, ho pratiche relative a: {s.get('titolo')}. Vorrei supporto.")
        tastiera = {
            "inline_keyboard": [
                [{"text": "💬 Supporto Pratiche su WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}],
                [{"text": "📄 Scheda Tecnica Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["INSTALLATORI"], msg, reply_markup=tastiera)

    # 3. PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg = (
            f"📐 *ANALISI NORMATIVA & ASSEVERAZIONI*\n"
            f"Rilevanza tecnica: {stelle}\n\n"
            f"📌 *{s.get('titolo')}*\n"
            f"🏛 *Autorità:* {s.get('ente')}\n"
            f"⚖️ *Quadro normativo:* {s.get('norma_riferimento')}\n"
            f"📑 *Parametri tecnici & DNSH:* {s.get('asseverazioni_dnsh')}\n"
            f"🔄 *Cumulabilità:* {s.get('cumulabilita')}\n"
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
    """Invia una scheda di approfondimento su una misura attiva se non ci sono novità da 7 giorni."""
    print("\n[VERIFICA SETTIMANALE] Nessuna notifica recente. Ricerca focus da pubblicare...")
    
    focus_scelto = None
    for f in FOCUS_SETTIMANALI:
        if not elemento_gia_notificato(f["chiave"]):
            focus_scelto = f
            break
            
    if not focus_scelto:
        focus_scelto = random.choice(FOCUS_SETTIMANALI)

    print(f"  -> Attivazione Rubrica Focus: {focus_scelto['titolo']}")

    # Invio Canale Obiettivo Ambiente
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
            f"#ObiettivoAmbiente #FocusEnergia #Efficienza"
        )
        testo_wa = quote(f"Salve, vi contatto tramite Obiettivo Ambiente per approfondire il Focus: {focus_scelto['titolo']}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Gratuito", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    # Invio Canale Enertekno PMI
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
# AVVIO OPERATIVO
# -------------------------------------------------------------
def avvia_agente():
    print("=== AVVIO MONITORAGGIO MULTI-CANALE ENERTEKNO ===")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente.")
        return

    init_db()

    voci = estrai_novita_fonti()
    print(f"Scansione completata: trovati {len(voci)} elementi complessivi.\n")

    conteggio_inviati = 0
    chiamate_ai_effettuate = 0
    MAX_CHIAMATE_AI = 6  
    TARGET_INVII = 2     

    for idx, voce in enumerate(voci, start=1):
        if conteggio_inviati >= TARGET_INVII or chiamate_ai_effettuate >= MAX_CHIAMATE_AI:
            print(f"\n[Completamento ciclo] Inviate {conteggio_inviati} schede, eseguite {chiamate_ai_effettuate} chiamate AI.")
            break

        id_elemento = voce["id"]
        titolo_sintetico = voce["titolo"][:42].strip()

        # Log trasparente: Controllo archivio
        if elemento_gia_notificato(id_elemento):
            print(f"[{idx:02d}/{len(voci)}] [GIÀ NOTIFICATO] {titolo_sintetico}...")
            continue

        testo, allegati = analizza_pagina(voce["link"])
        if len(testo) < 80:
            print(f"[{idx:02d}/{len(voci)}] [TESTO INSUFFICIENTE] {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        # Log trasparente: Verifica pertinenza con parole chiave
        if not ha_attinenza_energetica(voce["titolo"], testo):
            print(f"[{idx:02d}/{len(voci)}] [NON ENERGETICO] {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        # Inoltro a Gemini per qualificazione
        print(f"\n[{idx:02d}/{len(voci)}] >>> [ANALISI AI AVVIATA] {titolo_sintetico}...")
        chiamate_ai_effettuate += 1
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Inoltro schede per i target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati += 1
            registra_elemento(id_elemento, tipologia='bando')
        else:
            print("  -> Valutato dall'AI come non pertinente.")
            registra_elemento(id_elemento, tipologia='non_pertinente')

    # CONTROLLO FALLBACK SETTIMANALE
    if conteggio_inviati == 0:
        invii_recenti = notifiche_inviate_ultimi_giorni(giorni=7)
        print(f"\nVerifica attività: {invii_recenti} notifiche inviate negli ultimi 7 giorni.")
        if invii_recenti == 0:
            esegui_focus_settimanale()
            conteggio_inviati += 1

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
