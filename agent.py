import os
import re
import io
import time
import json
import shutil
import sqlite3
import random
import textwrap
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
import feedparser
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from urllib.parse import urlparse, urlunparse, urljoin, quote
from google import genai
from google.genai import types
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

# -------------------------------------------------------------
# FUSO ORARIO ITALIANO (EVITA SFASAMENTI UTC SU GITHUB ACTIONS)
# -------------------------------------------------------------
TZ_ITALIA = ZoneInfo("Europe/Rome")


def adesso_italia():
    return datetime.now(TZ_ITALIA)


# -------------------------------------------------------------
# CONFIGURAZIONE CANALI, PROFILO EGE E CONTATTI
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
WHATSAPP_NUMERO = "393517591236"
WHATSAPP_DISPLAY = "+39 351 759 1236"

NOME_EGE = "Luca Benetton"
CERTIFICAZIONE_EGE = "EGE Certificato UNI CEI 11339 (Settore Industriale e Civile)"
SITO_ENERTEKNO = "https://www.enertekno.it"
CARTELLA_GUIDE_AI = "guide_tecniche"

CANALI = {
    "PMI_ENERTEKNO": "-1004401878723",       # Canale Diretto Enertekno
    "OBIETTIVO_AMBIENTE": "-1004296691972",  # Sportello Obiettivo Ambiente
    "INSTALLATORI": "-1004405148343",        # Installatori Tech (Conto Termico & Agevolazioni)
    "PROFESSIONISTI": "-1004334924733",      # Professionisti & Consulenti
    "ENTI": "-1004352243891"                 # Enti & PA
}

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()

LINKEDIN_ACCESS_TOKEN = (os.getenv("LINKEDIN_ACCESS_TOKEN") or "").strip()
LINKEDIN_PERSON_URN = (os.getenv("LINKEDIN_PERSON_URN") or "").strip()

FB_PAGE_ID = (os.getenv("FB_PAGE_ID") or "").strip()
FB_PAGE_ACCESS_TOKEN = (os.getenv("FB_PAGE_ACCESS_TOKEN") or "").strip()

WP_URL = (os.getenv("WP_URL") or "").strip().rstrip("/")
WP_USER = (os.getenv("WP_USER") or "").strip()
WP_APP_PASSWORD = (os.getenv("WP_APP_PASSWORD") or "").strip()

MODELLI_DISPONIBILI = [
    "gemini-3.8-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite"
]

MAX_NOTIFICHE_GIORNALIERE = 3     # Max 3 schede Telegram al giorno
MAX_POST_SOCIAL_GIORNALIERI = 1   # Max 1 post al giorno su LinkedIn e Facebook
MAX_POST_LINKEDIN_SETTIMANA = 4   # Max 4 post a settimana su LinkedIn
MAX_CHIAMATE_AI = 20
MAX_WORKERS_RETE = 8

CARTELLA_POST_MANUALI = "manual_posts"
CARTELLA_POST_PUBBLICATI = "published"

HEADERS_HTTP = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

# Blocco rigido di sessione: impedisce in ogni caso più di 1 post per esecuzione
SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE = {
    "linkedin": False,
    "facebook": False
}

# Stato runtime per evitare di perdere minuti su modelli in 503/down
_GENAI_CLIENT = None
_ERRORI_CONSECUTIVI_MODELLO = {}
_MODELLI_IN_COOLDOWN = set()
_CACHE_IDS_NOTIFICATI = set()

# -------------------------------------------------------------
# SETTORI TARGET VERTICALI ENERTEKNO
# -------------------------------------------------------------
SETTORI_VERTICALI = [
    "Agroalimentare (pastifici, industria alimentare, industria dolciaria, industria avicola, caseifici, trasformazione)",
    "Manifatturiero (lavorazione plastica, gomma, alluminio, ferro, trattamenti termici industriali, farmaceutica, tessile, metalmeccanica)",
    "Logistica & Catena del Freddo (magazzini refrigerati, hub logistici, celle frigorifere)",
    "Hotel & Terziario (strutture ricettive, centri commerciali, direzionale, cliniche/RSA)",
    "Condomini Centralizzati & Residenziale (centrali termiche condominiali, contabilizzazione, riqualificazione impianti)"
]

# -------------------------------------------------------------
# SCADENZE ENERGIVORE / GASIVORE & DIAGNOSI (ALERT 3 MESI PRIMA)
# -------------------------------------------------------------
SCADENZE_ENERGIVORE = [
    {
        "codice": "ENEA_31_MARZO",
        "mese_scadenza": 3,
        "giorno_scadenza": 31,
        "giorni_preavviso": 90,
        "titolo": "SCADENZA ENERGIVORE & DIAGNOSI | COMUNICAZIONE ANNUALE RISPARMI ENEA (ENTRO IL 31 MARZO)",
        "settori": "Manifatturiero (plastica, gomma, alluminio, ferro, trattamenti termici, farmaceutica, tessile, metalmeccanica) e Agroalimentare (pastifici, dolciaria, avicola)",
        "descrizione_tecnica": "Entro il 31 marzo le imprese soggette a Diagnosi Energetica obbligatoria (D.Lgs. 102/2014) devono comunicare all'ENEA i risparmi energetici conseguiti nell'anno solare precedente tramite il portale Audit102.",
        "azione_enertekno": "Muoversi almeno 3 mesi prima permette di raccogliere i dati dai misuratori di reparto, validare gli IPE (Indicatori di Prestazione Energetica) e trasmettere la rendicontazione senza incorrere in sanzioni.",
        "link_ufficiale": "https://www.efficienzaenergetica.enea.it/per-le-imprese/diagnosi-energetiche.html",
        "image_prompt": "Industrial energy manager inspecting electrical sub-metering panels in a modern Italian manufacturing factory"
    },
    {
        "codice": "CSEA_ENERGIVORE_16_NOV",
        "mese_scadenza": 11,
        "giorno_scadenza": 16,
        "giorni_preavviso": 90,
        "titolo": "IMPRESE ENERGIVORE & GASIVORE | PREPARAZIONE ISCRIZIONE ELENCHI CSEA E CONDIZIONALITÀ GREEN",
        "settori": "Manifatturiero (lavorazione plastica, gomma, alluminio, ferro, trattamenti termici, farmaceutica, tessile, metalmeccanica), Agroalimentare (pastifici, industria alimentare, dolciaria, avicola) e Logistica del Freddo",
        "descrizione_tecnica": "Tra il 30 settembre e il 16 novembre apre la sessione ordinaria sul Portale CSEA per l'iscrizione agli Elenchi delle imprese a forte consumo di energia elettrica (elettrivore) e gas naturale (gasivore). Per le elettrivore (D.M. 256/2024) è obbligatorio aver caricato una Diagnosi Energetica valida su ENEA prima della domanda e rispettare almeno una delle 'condizionalità green' (interventi da diagnosi, copertura rinnovabile >=30% o garanzie d'origine).",
        "azione_enertekno": "Partire 3 mesi prima è indispensabile per calcolare gli indici VAL/fatturato, verificare i consumi per POD/PDR e redigere o aggiornare la Diagnosi Energetica prima dell'apertura del portale CSEA.",
        "link_ufficiale": "https://www.csea.it/",
        "image_prompt": "High voltage industrial transformer and rooftop solar photovoltaic plant on a large food and metal manufacturing facility"
    },
    {
        "codice": "DIAGNOSI_ENEA_5_DIC",
        "mese_scadenza": 12,
        "giorno_scadenza": 5,
        "giorni_preavviso": 90,
        "titolo": "OBBLIGO DIAGNOSI ENERGETICA UNI CEI EN 16247 | SCADENZA ENEA 5 DICEMBRE (SOGLIA 10 TJ / ENERGIVORE)",
        "settori": "Manifatturiero (trattamenti termici, plastica, gomma, alluminio, ferro, farmaceutica, tessile, metalmeccanica), Agroalimentare (pastifici, dolciaria, avicola) e Grandi Strutture Terziario/Logistica",
        "descrizione_tecnica": "Entro il 5 dicembre (con caricamento sul portale ENEA Audit102 entro il 22 dicembre) scade l'obbligo di redazione e invio della Diagnosi Energetica conforme alla norma UNI CEI EN 16247 per grandi imprese, imprese energivore iscritte agli elenchi CSEA e imprese con consumo annuo superiore a 10 TJ (Direttiva EED). Le sanzioni amministrative arrivano fino a 40.000 € per mancata diagnosi e fino a 20.000 € per diagnosi non conforme (profili di carico quartorari e monitoraggio per aree).",
        "azione_enertekno": "Una diagnosi conforme ENEA richiede 8–12 settimane tra rilievi in campo, profili quartorari e modello energetico: avviare l'audit 3 mesi prima evita l'ingorgo autunnale e trasforma l'obbligo in un piano di rientro con Conto Termico e incentivi.",
        "link_ufficiale": "https://www.efficienzaenergetica.enea.it/per-le-imprese/diagnosi-energetiche.html",
        "image_prompt": "Engineers performing thermal imaging and energy audit on industrial furnaces and food processing machinery"
    }
]

# -------------------------------------------------------------
# PRE-FILTRI TEMATICI (CON REGEX PER EVITARE FALSI POSITIVI)
# -------------------------------------------------------------
PAROLE_CORE_ENERGIA = [
    "efficienza energetica", "transizione energetica", "bess",
    "fotovolt", "agrivoltaic", "pompa di calore", "pompe di calore", "conto termico",
    "processi produttivi", "processo produttivo", "diagnosi energetica",
    "accumulo", "batterie", "storage", "transizione 5.0", "cer",
    "comunità energet", "cogeneraz", "recupero termico", "inverter",
    "bems", "auditing energetico", "uni cei en 16247", "ecobonus",
    "detrazioni fiscali", "detrazione", "rinnovabil", "energivor", "gasivor",
    "caro energia", "bollette", "bolletta", "autoconsumo", "sostenibilità energetica",
    "fer x", "fer-x", "ferx", "aste gse", "tariffa incentivante",
    "autoconsumo diffuso", "distretti energetici", "energia elettrica"
]

PAROLE_CONTESTO_NORMATIVO = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "dl", "d.l.", "dm", "d.m.", "ddl", "legge di bilancio", "manovra",
    "voucher", "cciaa", "camera di commercio", "circolare", "regole",
    "portaltermico", "gse", "enea", "arera", "csea", "norma", "delibera",
    "dgr", "scadenza", "investiment", "risparmio", "impiant", "mercato",
    "prezz", "interpello", "tariff", "asta", "aste", "cumul", "tetto",
    "sgrav", "oneri di sistema", "modulo", "moduli", "distrett"
]

PAROLE_ESCLUSIONE = [
    "infrastruttur", "autostrad", "ferrovi", "stradal", "ponte", "viadotto",
    "porto", "aeroporto", "trasporto pubblico", "metropolitana", "ciclovia",
    "fogna", "fognatur", "acquedotto", "dissesto idrogeologico", "lavori stradali",
    "asfaltatura", "rotatoria", "galleria", "viabilità", "edilizia scolastica",
    "marchi+", "disegni+", "brevetti+", "startup innovativa", "voucher connettività",
    "borse di studio", "concorso pubblico", "assunzione", "graduatoria personale",
    "premio", "premi", "giuria", "convegno", "convegni", "webinar",
    "tavola rotonda", "fiera", "fiere", "cerimonia", "premiazione"
]

REGEX_CORE = [re.compile(r'\b' + re.escape(k), re.IGNORECASE) for k in PAROLE_CORE_ENERGIA]
REGEX_CONTESTO = [re.compile(r'\b' + re.escape(k), re.IGNORECASE) for k in PAROLE_CONTESTO_NORMATIVO]
# Per "cer", "dl", "dm", "ddl", "premio", "premi", "fiera" evita match parziali dentro altre parole
_ESATTE = {"cer", "dl", "dm", "ddl", "premio", "premi", "fiera", "fiere", "bess", "ferx", "asta", "aste"}
REGEX_CORE = [
    re.compile(r'\b' + re.escape(k) + (r'\b' if k in _ESATTE else ''), re.IGNORECASE)
    for k in PAROLE_CORE_ENERGIA
]
REGEX_CONTESTO = [
    re.compile(r'\b' + re.escape(k) + (r'\b' if k in _ESATTE else ''), re.IGNORECASE)
    for k in PAROLE_CONTESTO_NORMATIVO
]
REGEX_ESCLUSIONE = [
    re.compile(r'\b' + re.escape(k) + (r'\b' if k in _ESATTE else ''), re.IGNORECASE)
    for k in PAROLE_ESCLUSIONE
]

# -------------------------------------------------------------
# SCHEDE PROCEDURALI CONTO TERMICO & BESS (PER COMANDO /contotermico)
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
# CLIENT GEMINI CONDIVISO (CON TIMEOUT)
# -------------------------------------------------------------
def get_genai_client():
    global _GENAI_CLIENT
    if _GENAI_CLIENT is None:
        _GENAI_CLIENT = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=35000)  # 35s max per chiamata
        )
    return _GENAI_CLIENT


# -------------------------------------------------------------
# PULIZIA RIGOROSA LINK ESTERNI PER POST SOCIAL
# -------------------------------------------------------------
def rimuovi_link_esterni(testo):
    """Rimuove qualsiasi URL (http, https, www, wa.me) per massimizzare la portata organica."""
    if not testo:
        return ""
    testo_pulito = re.sub(r'https?://\S+', '', testo)
    testo_pulito = re.sub(r'www\.\S+', '', testo_pulito)
    testo_pulito = re.sub(r'\n{3,}', '\n\n', testo_pulito)
    return testo_pulito.strip()


# -------------------------------------------------------------
# VALIDAZIONE RIGOROSA CONTENUTO SCHEDE TELEGRAM (ANTI N/A)
# -------------------------------------------------------------
VALORI_VUOTI_O_INVALIDI = {
    "", "n/a", "na", "none", "null", "non applicabile", "non disponibile",
    "non previsto", "nessuno", "nessuna", "-", "—", "nd", "n.d."
}


def valore_significativo(val):
    if val is None:
        return False
    testo = str(val).strip()
    if len(testo) < 8:
        return False
    testo_low = testo.lower().rstrip(".")
    if testo_low in VALORI_VUOTI_O_INVALIDI:
        return False
    if testo_low.startswith("non applicabile") or testo_low.startswith("n/a"):
        return False
    return True


def scheda_valida(scheda_dict, campi_obbligatori):
    if not isinstance(scheda_dict, dict):
        return False
    validi = sum(1 for k in campi_obbligatori if valore_significativo(scheda_dict.get(k)))
    return validi >= 2


def formatta_hashtag(lista_tag, fallback="#EnerTekno #EfficienzaEnergetica"):
    if not lista_tag or not isinstance(lista_tag, list):
        return fallback
    puliti = []
    for t in lista_tag[:4]:
        tag = str(t).strip()
        if not tag:
            continue
        if not tag.startswith("#"):
            tag = "#" + re.sub(r'\s+', '', tag)
        puliti.append(tag)
    return " ".join(puliti) if puliti else fallback


# -------------------------------------------------------------
# DATABASE E GESTIONE SCHEMA + CACHE IN MEMORIA
# -------------------------------------------------------------
def normalizza_url(url):
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, '', '', ''))


def init_db():
    global _CACHE_IDS_NOTIFICATI
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS elementi_notificati (
            id TEXT PRIMARY KEY,
            data_inserimento TEXT,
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
            data_inserimento TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS stato_bot (
            chiave TEXT PRIMARY KEY,
            valore TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS log_social (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            piattaforma TEXT,
            data_inserimento TEXT
        )
    """)
    c.execute("SELECT id FROM elementi_notificati")
    _CACHE_IDS_NOTIFICATI = {row[0] for row in c.fetchall()}
    conn.commit()
    conn.close()


def elemento_gia_notificato(identificativo):
    identificativo_norm = normalizza_url(identificativo) if identificativo.startswith('http') else identificativo
    return identificativo_norm in _CACHE_IDS_NOTIFICATI


def registra_elemento(identificativo, tipologia='bando'):
    identificativo_norm = normalizza_url(identificativo) if identificativo.startswith('http') else identificativo
    ora_iso = adesso_italia().strftime('%Y-%m-%d %H:%M:%S')
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute(
        "INSERT OR IGNORE INTO elementi_notificati (id, data_inserimento, tipologia) VALUES (?, ?, ?)",
        (identificativo_norm, ora_iso, tipologia)
    )
    conn.commit()
    conn.close()
    _CACHE_IDS_NOTIFICATI.add(identificativo_norm)


def notifiche_inviate_oggi():
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    inizio_giornata = adesso_italia().strftime('%Y-%m-%d 00:00:00')
    c.execute("""
        SELECT COUNT(*) FROM elementi_notificati 
        WHERE data_inserimento >= ? 
          AND tipologia = 'notizia_o_bando'
    """, (inizio_giornata,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio


def post_social_pubblicati_oggi(piattaforma):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    inizio_giornata = adesso_italia().strftime('%Y-%m-%d 00:00:00')
    c.execute("""
        SELECT COUNT(*) FROM log_social
        WHERE piattaforma = ? AND data_inserimento >= ?
    """, (piattaforma, inizio_giornata))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio


def puo_pubblicare_su_linkedin():
    if SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE["linkedin"]:
        return False
    if post_social_pubblicati_oggi("linkedin") >= MAX_POST_SOCIAL_GIORNALIERI:
        return False
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    sette_giorni_fa = (adesso_italia() - timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    c.execute("""
        SELECT COUNT(*) FROM log_social
        WHERE piattaforma = 'linkedin' AND data_inserimento >= ?
    """, (sette_giorni_fa,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio < MAX_POST_LINKEDIN_SETTIMANA


def puo_pubblicare_su_facebook():
    if SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE["facebook"]:
        return False
    return post_social_pubblicati_oggi("facebook") < MAX_POST_SOCIAL_GIORNALIERI


def registra_post_social(piattaforma):
    SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE[piattaforma] = True
    ora_iso = adesso_italia().strftime('%Y-%m-%d %H:%M:%S')
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("INSERT INTO log_social (piattaforma, data_inserimento) VALUES (?, ?)", (piattaforma, ora_iso))
    conn.commit()
    conn.close()


def salva_scheda_archivio(id_scheda, titolo, target, testo_scheda):
    ora_iso = adesso_italia().strftime('%Y-%m-%d %H:%M:%S')
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO archivio_schede (id, titolo, target, testo_scheda, data_inserimento)
        VALUES (?, ?, ?, ?, ?)
    """, (id_scheda, titolo, target, testo_scheda, ora_iso))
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
# GENERAZIONE CARD GRAFICA CON COLORI ISTITUZIONALI ENERTEKNO
# -------------------------------------------------------------
def genera_card_grafica_fallback(titolo_box, etichetta_settore="EFFICIENZA & TRANSIZIONE"):
    w, h = 1200, 675
    img = Image.new("RGB", (w, h), color=(6, 40, 52))
    draw = ImageDraw.Draw(img)

    for y in range(h):
        r = int(6 + (y / h) * 6)
        g = int(38 + (y / h) * 24)
        b = int(50 + (y / h) * 28)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    draw.rectangle([0, 0, 24, h], fill=(16, 227, 178))

    badge_text = f"ENERTEKNO • {etichetta_settore.upper()}"[:48]
    badge_w = min(1100, max(380, len(badge_text) * 17 + 45))
    draw.rectangle([70, 62, 70 + badge_w, 116], fill=(16, 227, 178))

    try:
        font_badge = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
        font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 45)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
    except Exception:
        font_badge = ImageFont.load_default()
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((88, 76), badge_text, fill=(6, 40, 52), font=font_badge)

    righe = textwrap.wrap(titolo_box.upper(), width=35)[:5]
    y_text = 160
    for riga in righe:
        draw.text((70, y_text), riga, fill=(255, 255, 255), font=font_title)
        y_text += 62

    draw.line([(70, 525), (1130, 525)], fill=(16, 227, 178), width=2)
    draw.text(
        (70, 555),
        f"{NOME_EGE} • EGE Certificato UNI CEI 11339  |  WhatsApp {WHATSAPP_DISPLAY}",
        fill=(16, 227, 178),
        font=font_sub
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def genera_immagine_social(prompt_immagine, titolo_box, etichetta_settore="EFFICIENZA ENERGETICA"):
    try:
        client = get_genai_client()
        prompt_completo = (
            f"Generate an editorial corporate photograph (16:9 widescreen aspect ratio) for an Italian renewable energy "
            f"and industrial energy efficiency company: {prompt_immagine}. "
            f"Clean daylight industrial/commercial architectural photography, realistic lighting, high resolution, "
            f"strictly no text, no words, no numbers, no logos, no watermarks."
        )
        response = client.models.generate_content(
            model="gemini-2.5-flash-image",
            contents=prompt_completo,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio="16:9")
            )
        )
        if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
            for part in response.candidates[0].content.parts:
                if part.inline_data and part.inline_data.data:
                    mime = part.inline_data.mime_type or "image/png"
                    print("    [Immagine AI OK] Fotografia reale generata con gemini-2.5-flash-image.")
                    return part.inline_data.data, mime
    except Exception as e:
        print(f"    [Immagine AI WARN] Uso card grafica EnerTekno di fallback ({e})")

    return genera_card_grafica_fallback(titolo_box, etichetta_settore), "image/png"


# -------------------------------------------------------------
# GESTIONE POST MANUALI (CARTELLA manual_posts/YYYY-MM-DD.md)
# -------------------------------------------------------------
def gestisci_post_manuale_del_giorno():
    os.makedirs(CARTELLA_POST_MANUALI, exist_ok=True)
    os.makedirs(CARTELLA_POST_PUBBLICATI, exist_ok=True)

    oggi_str = adesso_italia().strftime("%Y-%m-%d")
    percorso_file = os.path.join(CARTELLA_POST_MANUALI, f"{oggi_str}.md")

    if not os.path.exists(percorso_file):
        return False

    print(f"\n>>> [POST MANUALE RILEVATO] Trovato {percorso_file}!")
    with open(percorso_file, "r", encoding="utf-8") as f:
        contenuto_raw = f.read().strip()

    if not contenuto_raw:
        print("    [WARN] Il file manuale è vuoto, lo ignoro.")
        return False

    righe = [r.strip().strip("*#") for r in contenuto_raw.splitlines() if r.strip()]
    titolo_card = righe[0][:90] if righe else "APPROFONDIMENTO ENERTEKNO"

    testo_pulito = rimuovi_link_esterni(contenuto_raw)

    testo_linkedin = testo_pulito
    if "?" not in testo_linkedin:
        testo_linkedin += "\n\nQual è la vostra esperienza su questo tema in azienda? Confrontiamoci nei commenti 👇"
    if "luca benetton" not in testo_linkedin.lower():
        testo_linkedin += f"\n\nAnalisi a cura di {NOME_EGE} — Desk Tecnico EnerTekno | {CERTIFICAZIONE_EGE}."

    testo_facebook = testo_pulito
    if "whatsapp" not in testo_facebook.lower():
        testo_facebook += f"\n\n💬 Raccontaci la tua esperienza nei commenti o scrivici su WhatsApp al {WHATSAPP_DISPLAY} per un confronto tecnico."

    img_bytes, mime_type = genera_immagine_social(
        f"Italian industrial energy efficiency engineering, solar panels and modern industrial facility, {titolo_card}",
        titolo_card,
        "FOCUS ENERTEKNO"
    )

    li_ok = pubblica_linkedin(testo_linkedin, img_bytes=img_bytes, mime_type=mime_type, forza_pubblicazione=True)
    fb_ok = pubblica_facebook(testo_facebook, img_bytes=img_bytes, mime_type=mime_type, forza_pubblicazione=True)

    if li_ok or fb_ok:
        destinazione = os.path.join(CARTELLA_POST_PUBBLICATI, f"{oggi_str}.md")
        shutil.move(percorso_file, destinazione)
        print(f"    [OK] Post manuale pubblicato e archiviato in {destinazione}.")
        return True

    print("    [ERRORE] Pubblicazione post manuale fallita su entrambi i social.")
    return False


# -------------------------------------------------------------
# TRASMISSIONE TELEGRAM
# -------------------------------------------------------------
def invia_telegram(chat_id, testo, reply_markup=None):
    if not TELEGRAM_BOT_TOKEN:
        print("    [Telegram ERRORE] TELEGRAM_BOT_TOKEN assente nei Secrets.")
        return

    url_api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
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
            print(f"    [Telegram WARN] Markdown fallito su {chat_id} ({r.status_code}: {r.text}), riprovo testo normale...")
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
    if not TELEGRAM_BOT_TOKEN:
        return

    last_update_id = int(leggi_stato_bot("last_telegram_update_id", "0"))
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates?offset={last_update_id + 1}&timeout=3"

    try:
        r = requests.get(url, timeout=8)
        if r.status_code != 200:
            return
        aggiornamenti = r.json().get("result", [])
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
                    "🔍 `/cerca <parola>` : cerca bandi e misure archiviate (es. `/cerca bess`, `/cerca fer x`)\n"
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
                    f"👤 Referente Tecnico: {NOME_EGE} ({CERTIFICAZIONE_EGE})\n"
                    f"💬 WhatsApp Consulenza Pratiche: {WHATSAPP_DISPLAY}\n"
                    "✉️ Email: desk@enertekno.it | sostenibilita@obiettivoambiente.com"
                )
                invia_telegram(chat_id, recapito)

        scrivi_stato_bot("last_telegram_update_id", max_id)
    except Exception as e:
        print(f"    [Telegram Comandi ERRORE] {e}")


# -------------------------------------------------------------
# PRE-FILTRO LOCALE CON MOTIVO ESPLICITO
# -------------------------------------------------------------
def verifica_esclusione_titolo(titolo):
    for rx in REGEX_ESCLUSIONE:
        m = rx.search(titolo)
        if m:
            return m.group(0)
    return None


def ha_attinenza_stretta(titolo, testo):
    esclusa = verifica_esclusione_titolo(titolo)
    if esclusa:
        return False, f"esclusa nel titolo: '{esclusa}'"

    contenuto = titolo + " " + testo
    if not any(rx.search(contenuto) for rx in REGEX_CORE):
        return False, "nessuna keyword core energia"

    if not any(rx.search(contenuto) for rx in REGEX_CONTESTO):
        return False, "nessun contesto normativo/incentivo"

    return True, "ok"


# -------------------------------------------------------------
# RACCOLTA FONTI MAPPATE IN PARALLELO (SITI + RSS)
# -------------------------------------------------------------
def _scarica_sito_prioritario(sito):
    risultati = []
    try:
        r = requests.get(sito['url'], headers=HEADERS_HTTP, timeout=7)
        soup = BeautifulSoup(r.text, 'html.parser')
        trovati = 0
        for a in soup.find_all('a', href=True):
            href = a['href']
            testo = a.get_text(strip=True)
            if len(testo) <= 12:
                continue
            if verifica_esclusione_titolo(testo):
                continue

            stringa_controllo = (href + " " + testo).lower()
            if any(k in stringa_controllo for k in [
                'efficienza energetica', 'transizione energetica', 'bess',
                'fotovolt', 'agrivoltaic', 'pompa di calore', 'pompe di calore',
                'conto termico', 'accumulo', 'batterie', 'transizione 5.0',
                'cer', 'diagnosi energetica', 'energivor', 'gasivor', 'csea',
                'fer x', 'fer-x', 'ferx', 'aste gse', 'bollett',
                'legge di bilancio', 'manovra', 'bando', 'contribut', 'voucher', 'incentiv'
            ]):
                if href.startswith('/'):
                    href = urljoin(sito['url'], href)
                elif not href.startswith('http'):
                    continue

                risultati.append({
                    "id": href,
                    "titolo": testo,
                    "link": href,
                    "fonte": sito['fonte']
                })
                trovati += 1
                if trovati >= 6:
                    break
    except Exception:
        pass
    return risultati


def _scarica_feed_rss(feed):
    risultati = []
    try:
        r = requests.get(feed['url'], headers=HEADERS_HTTP, timeout=7)
        dati = feedparser.parse(r.content)
        for voce in dati.entries[:10]:
            if hasattr(voce, 'link'):
                risultati.append({
                    "id": voce.link,
                    "titolo": getattr(voce, 'title', 'Aggiornamento'),
                    "link": voce.link,
                    "fonte": feed['fonte']
                })
    except Exception:
        pass
    return risultati


def estrai_novita_fonti():
    siti_prioritari = [
        {"url": "https://www.gse.it/servizi-per-te/efficienza-energetica/conto-termico", "fonte": "GSE - Conto Termico"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/servizi-per-te/fonti-rinnovabili/fer-x-transitorio", "fonte": "GSE - FER X"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Regole Operative"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Decreti Energia"},
        {"url": "https://www.mimit.gov.it/it/notizie-stampa", "fonte": "MIMIT - Incentivi & Transizione Imprese"},
        {"url": "https://www.arera.it/atti-e-provvedimenti/delibere", "fonte": "ARERA - Normativa Tecnica & Reti"},
        {"url": "https://www.csea.it/", "fonte": "CSEA - Energivore & Gasivore"},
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

    feed_rss = [
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News Operative"},
        {"url": "https://www.enea.it/it/stampa/news/RSS", "fonte": "ENEA - Efficienza Energetica"},
        {"url": "https://www.fiscooggi.it/rss.xml", "fonte": "Agenzia Entrate - FiscoOggi"},
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"},
        {"url": "https://www.qualenergia.it/feed/", "fonte": "QualEnergia - Normativa & Mercato"},
        {"url": "https://www.rinnovabili.it/feed/", "fonte": "Rinnovabili.it - Transizione & BESS"},
        {"url": "https://www.canaleenergia.com/feed/", "fonte": "Canale Energia - Mercato & Reti"},
        {"url": "https://fire-italia.org/feed/", "fonte": "FIRE - Energy Management & Energivore"},
        {"url": "https://www.italiasolare.eu/feed/", "fonte": "Italia Solare - Fotovoltaico & Accumulo"},
        {"url": "https://www.edilportale.com/rss/news.xml", "fonte": "Edilportale - Impianti & Conto Termico"},
        {"url": "https://www.foodweb.it/feed/", "fonte": "Settore Agroalimentare - FoodWeb"},
        {"url": "https://www.tecnelab.it/feed/", "fonte": "Settore Manifatturiero & Meccanica - Tecnelab"},
        {"url": "https://www.plastix.it/feed/", "fonte": "Settore Plastica & Gomma - Plastix"},
        {"url": "https://www.logisticamente.it/feed/", "fonte": "Settore Logistica & Freddo - Logisticamente"},
        {"url": "https://www.ttgitalia.com/feed/", "fonte": "Settore Hotel & Hospitality - TTG"}
    ]

    novita_prioritarie = []
    novita_secondarie = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS_RETE) as executor:
        fut_siti = [executor.submit(_scarica_sito_prioritario, s) for s in siti_prioritari]
        fut_rss = [executor.submit(_scarica_feed_rss, f) for f in feed_rss]

        for f in as_completed(fut_siti):
            novita_prioritarie.extend(f.result())
        for f in as_completed(fut_rss):
            novita_secondarie.extend(f.result())

    random.shuffle(novita_secondarie)
    return novita_prioritarie + novita_secondarie


# -------------------------------------------------------------
# DOWNLOAD PDF ED ESTRAZIONE PAGINA
# -------------------------------------------------------------
def scarica_primo_pdf(allegati, max_bytes=4 * 1024 * 1024):
    for doc in allegati:
        url_file = doc.get("url", "")
        if url_file.lower().endswith(".pdf") or "pdf" in url_file.lower():
            try:
                r = requests.get(url_file, headers=HEADERS_HTTP, stream=True, timeout=10)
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
        r = requests.get(url, headers=HEADERS_HTTP, timeout=7)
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
        return testo[:15000], allegati[:4]
    except Exception:
        return "", []


# -------------------------------------------------------------
# VALUTAZIONE AI RIGOROSA + CIRCUIT BREAKER ANTI-503
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    pdf_bytes, nome_pdf = scarica_primo_pdf(allegati)
    elenco_settori = "\n".join(f"  - {s}" for s in SETTORI_VERTICALI)
    settore_suggerito_oggi = random.choice(SETTORI_VERTICALI)

    prompt = f"""
    Sei il Direttore Tecnico e Commerciale di Enertekno ({NOME_EGE}, {CERTIFICAZIONE_EGE} — consulenza energetica, fotovoltaico, agrivoltaico, FER X, BESS, pompe di calore, Conto Termico, Transizione 5.0, diagnosi energetiche e pratiche imprese energivore/gasivore).
    Il tuo obiettivo su Telegram, LinkedIn e Facebook è:
1. Fornire schede tecniche e commerciali proprietarie, autorevoli e immediatamente azionabili (senza mai citare testate giornalistiche o blog come fonte).
2. Attirare potenziali clienti (imprenditori, direttori di stabilimento, amministratori di condominio) e stimolare il confronto tecnico con Energy Manager, progettisti e installatori.

    Fonte interna (solo per tua analisi, NON citarla nei testi): {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    SETTORI VERTICALI DI RIFERIMENTO ENERTEKNO:
{elenco_settori}

    CRITERI TASSATIVI DI AMMISSIONE (SE NON RIENTRA QUI, RISPONDI {{"pertinente": false}}):
1. TEMI AMMESSI:
  - Efficienza energetica (inclusa efficienza energetica nei processi produttivi / industriali).
  - Transizione energetica (Transizione 5.0, CER / Comunità Energetiche Rinnovabili, autoconsumo diffuso).
  - FER X (decreto FER X transitorio e definitivo, aste GSE, tariffe incentivanti per fotovoltaico, agrivoltaico e rinnovabili).
  - BESS (sistemi di accumulo elettrochimico / batterie).
  - Fotovoltaico, Agrivoltaico e Pompe di calore.
  - Conto Termico (2.0 / 3.0) e relative procedure/adempimenti GSE.
  - Imprese Energivore / Gasivore (elenchi CSEA, condizionalità green D.M. 256/2024, Diagnosi Energetiche D.Lgs. 102/2014 / UNI CEI EN 16247 / ENEA).
  - DL Bollette, caro energia, sgravi oneri di sistema, bandi, incentivi, interpelli fiscali e normative tecniche di riferimento (CEI, UNI, GSE, ENEA, ARERA, CSEA).
  - Legge di Bilancio / Manovra: SOLO nella parte dedicata agli aiuti/detrazioni/incentivi alle imprese e ai cittadini/famiglie in materia di efficienza energetica, transizione energetica, pompe di calore, fotovoltaico, BESS.
2. ESCLUSIONE ASSOLUTA (pertinente: false):
  - Premi, concorsi a premi, giurie, convegni, webinar, fiere, tavole rotonde o eventi promozionali privi di incentivi/bandi o regole operative.
  - Infrastrutture pubbliche (strade, ponti, ferrovie, porti, aeroporti, dighe, acquedotti, trasporto pubblico, lavori stradali).
  - Notizie politiche generiche, cronaca, geopolitica o temi ambientali privi di risvolti impiantistici, normativi o agevolativi.

    PUNTEGGIO DI TENDENZA E URGENZA B2B (`punteggio_tendenza` da 1 a 100):
    Assegna un punteggio intero da 1 a 100 in base all'attrattività e attualità della notizia per un post LinkedIn/Facebook oggi:
- 90–100: Apertura/chiusura imminente di bandi nazionali ad alta dotazione (es. Conto Termico 3.0, Transizione 5.0, FER X, Agrisolare), nuovi decreti/circolari GSE-ARERA-CSEA appena pubblicati o variazioni forti sui costi energia/bollette imprese.
- 75–89: Bandi regionali/camerali attivi con fondo perduto rilevante, chiarimenti operativi su diagnosi energetiche, BESS industriale o sgravi energivori.
- 50–74: Approfondimenti tecnici, dati di mercato o aggiornamenti normativi di medio interesse senza scadenza immediata.
- Sotto 50: Notizie marginali o poco rilevanti per i decisori aziendali.

    REGOLE FONDAMENTALI PER LE SCHEDE TELEGRAM (ANTI-N/A E WHITE-LABEL):
1. DIVIETO ASSOLUTO DI "N/A" O CAMPI VUOTI:
  - Non scrivere MAI "N/A", "Non applicabile", "Non disponibile" o simili.
  - Se un canale non è destinatario pertinente dell'articolo (ad esempio: articolo solo per residenziale/condomini -> NON riguarda le PMI), **OMETTI COMPLETAMENTE** la chiave `"PMI"` dall'oggetto `"schede"`.
  - Smistamento canali:
    - Solo PRIVATI / CONDOMINI / RESIDENZIALE: includi SOLO `"INSTALLATORI"` e `"PROFESSIONISTI"`.
    - IMPRESE / INDUSTRIA / ENERGIVORE / FER X / DL BOLLETTE / CONTO TERMICO: includi `"PMI"`, `"INSTALLATORI"`, `"PROFESSIONISTI"`.
    - Specificatamente per PUBBLICA AMMINISTRAZIONE (edifici pubblici): includi `"ENTI"`.
2. DISTINZIONE TRA BANDO E NOTA TECNICA (`tipo_scheda`):
  - Se l'articolo riguarda un **bando, incentivo, decreto attuativo, asta GSE o scadenza fiscale/normativa** con requisiti e termini: imposta `"tipo_scheda": "BANDO_INCENTIVO"`.
  - Se l'articolo è un **approfondimento tecnico, norma CEI/UNI, indagine sui consumi o analisi di mercato/prezzi energia** senza sportello/scadenza: imposta `"tipo_scheda": "APPROFONDIMENTO_TECNICO"`. In questo caso valorizza comunque tutti i campi della scheda in chiave consulenziale (cosa emerge dai dati, impatto sugli impianti/bollette, azione tecnica consigliata da Enertekno), senza mai lasciare campi vuoti.
3. STILE E HASHTAG:
  - Tono diretto da Desk Tecnico EnerTekno. Estrai sempre numeri concreti, percentuali, soglie kW/MWh e tempistiche.
  - Genera 3 hashtag pertinenti al tema reale (es. `["#EnerTekno", "#FERX", "#FotovoltaicoIndustriale"]` oppure `["#EnerTekno", "#PompeDiCalore", "#EfficienzaTermica"]`).

    REGOLE PER I POST SOCIAL (LINKEDIN & FACEBOOK):
- VERTICALIZZAZIONE SU UN SINGOLO SETTORE:
  - Se la notizia riguarda già un settore preciso (es. Agroalimentare, Plastica, Logistica, Hotel, Condomini), verticalizza su quel comparto.
  - Se la notizia è trasversale (es. Conto Termico, FER X, BESS, DL Bollette, CER), cala l'applicazione pratica esclusivamente su: "{settore_suggerito_oggi}", citando macchinari e criticità energetiche reali di quel settore.
- LINKEDIN_POST (max 1.150 caratteri): Gancio forte sull'impatto economico/operativo, 3 punti elenco con numeri e dettagli tecnici (profili di carico, cumulabilità, requisiti GSE/ENEA), ZERO link esterni, domanda aperta finale rivolta sia a imprenditori sia a Energy Manager/tecnici, chiudi con la firma breve *"Analisi a cura di {NOME_EGE} — Desk Tecnico EnerTekno | EGE UNI CEI 11339."* seguita da 4 hashtag pertinenti.
- FACEBOOK_POST (max 950 caratteri): Post divulgativo ad alto valore tecnico, punti elenco concreti, ZERO link esterni, domanda diretta + invito a commentare o scrivere su WhatsApp al {WHATSAPP_DISPLAY}.
- IMAGE_PROMPT: Descrizione fotografica in inglese (max 25 parole) coerente con il settore scelto, senza testo o loghi.

    Compila il JSON restituendo in `"schede"` ESCLUSIVAMENTE i canali realmente pertinenti:
    {{
      "pertinente": true,
      "punteggio_tendenza": 85,
      "tipo_scheda": "BANDO_INCENTIVO" oppure "APPROFONDIMENTO_TECNICO",
      "categoria": "ANTICIPAZIONE_MANOVRA" oppure "INCENTIVO_IMPRESE" oppure "INCENTIVO_PRIVATI_FAMIGLIE" oppure "PROCEDURA_CONTO_TERMICO_NORMATIVA",
      "settori_coinvolti": "Settore specifico",
      "settore_badge": "Etichetta breve max 28 caratteri per la grafica",
      "titolo_efficace": "TITOLO BREVE IN MAIUSCOLO CHIARO E OPERATIVO",
      "hashtag_telegram": ["#EnerTekno", "#Tema1", "#Tema2"],
      "image_prompt": "Descrizione fotografica in inglese",
      "linkedin_post": "Testo completo post LinkedIn senza link",
      "facebook_post": "Testo completo post Facebook senza link",
      "schede": {{
        "PMI": {{
          "settori_target": "Settore e lavorazioni coinvolte",
          "sintesi_vantaggio": "Cosa prevede la misura o cosa emerge dall'analisi tecnica (con numeri)",
          "esempio_rientro": "Impatto economico stimato, risparmio in bolletta o ROI impiantistico",
          "chi_accede_in_chiaro": "Destinatari o tipologia di impianti/aziende interessate",
          "come_funziona_sportello": "Iter operativo, regole GSE/ENEA o tempistiche di riferimento",
          "cosa_fare_ora": "Azione pratica consigliata subito dal Desk Enertekno"
        }},
        "INSTALLATORI": {{
          "opportunita_cantieri": "Tecnologie coinvolte (Pompe di calore, Fotovoltaico, BESS, recupero termico) e tipologia clienti",
          "procedure_adempimenti_ct": "Dettaglio pratico su procedure, vincoli tecnici, norme CEI/UNI o adempimenti GSE/ENEA",
          "leva_consulenza": "Come sfruttare questa leva commerciale e affidare la pratica al Desk Tecnico Enertekno",
          "scadenza": "Tempistiche operative o finestra di intervento"
        }},
        "PROFESSIONISTI": {{
          "quadro_normativo": "Riferimenti normativi e tecnici (Decreti, Regole GSE, Delibere ARERA, CSEA, Norme CEI/UNI)",
          "perizie_asseverazioni": "Requisiti di diagnosi energetica, APE, profili di carico o asseverazioni",
          "cumulo_incentivi": "Regole di cumulabilità, compatibilità o vincoli progettuali",
          "scadenza": "Scadenze o entrata in vigore"
        }},
        "ENTI": {{
          "opportunita_pa": "Misura o indicazione tecnica per edifici pubblici",
          "azione_rup": "Adempimenti per l'Ufficio Tecnico e RUP",
          "scadenza": "Scadenza o tempistiche"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome file ufficiale", "url": "https://..."}}]
    }}
    """

    client = get_genai_client()

    parti_contenuto = []
    if pdf_bytes:
        parti_contenuto.append(types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"))
        prompt += f"\n[Nota: analizza con priorità i requisiti tecnici del PDF '{nome_pdf}']"
    parti_contenuto.append(prompt)

    modelli_attivi = [m for m in MODELLI_DISPONIBILI if m not in _MODELLI_IN_COOLDOWN]
    if not modelli_attivi:
        # Se tutti in cooldown, resetta per un ultimo tentativo
        _MODELLI_IN_COOLDOWN.clear()
        modelli_attivi = MODELLI_DISPONIBILI

    for mod in modelli_attivi:
        try:
            print(f"    [AI] Valutazione verticale con {mod}...")
            response = client.models.generate_content(
                model=mod,
                contents=parti_contenuto,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            raw_text = response.text.strip()
            _ERRORI_CONSECUTIVI_MODELLO[mod] = 0
            time.sleep(1.5)
            return json.loads(raw_text)
        except Exception as e:
            err = str(e)
            print(f"    [AI ERRORE {mod}] {err[:180]}")
            if any(x in err for x in ("503", "UNAVAILABLE", "disconnected", "Timeout", "timeout")):
                _ERRORI_CONSECUTIVI_MODELLO[mod] = _ERRORI_CONSECUTIVI_MODELLO.get(mod, 0) + 1
                if _ERRORI_CONSECUTIVI_MODELLO[mod] >= 2:
                    _MODELLI_IN_COOLDOWN.add(mod)
                    print(f"    [AI COOLDOWN] {mod} saltato per il resto della run (errori 503/rete ripetuti).")
                time.sleep(1.5)
                continue
            elif "429" in err or "quota" in err.lower():
                _MODELLI_IN_COOLDOWN.add(mod)
                print(f"    [AI COOLDOWN] {mod} saltato per il resto della run (quota 429).")
                time.sleep(2)
                continue
            else:
                continue

    return {"pertinente": False, "errore_api": True}


# -------------------------------------------------------------
# DISPATCH 5 CANALI TELEGRAM (WHITE-LABEL ENERTEKNO, ZERO FONTI TERZE, ZERO N/A)
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale=""):
    schede = dati.get("schede", {})
    categoria = dati.get("categoria", "INCENTIVO_IMPRESE")
    tipo_scheda = dati.get("tipo_scheda", "BANDO_INCENTIVO")
    titolo_box = dati.get("titolo_efficace", "AGGIORNAMENTO EFFICIENZA ENERGETICA").upper()
    settori_coinvolti = dati.get("settori_coinvolti", "")
    tags_str = formatta_hashtag(dati.get("hashtag_telegram"), "#EnerTekno #EfficienzaEnergetica")

    allegati_istituzionali = [
        doc for doc in dati.get("documenti_utili", [])
        if any(dom in doc.get("url", "").lower() for dom in ["gse.it", "enea.it", "mase.gov", "mimit.gov", "arera.it", "csea.it", "gazzettaufficiale.it", "regione."])
    ]
    allegati_str = ""
    if allegati_istituzionali:
        allegati_str = "\n📄 *Documentazione ufficiale:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica PDF')}]({doc.get('url')})\n" for doc in allegati_istituzionali
        )

    avviso_bozza = ""
    if categoria == "ANTICIPAZIONE_MANOVRA":
        avviso_bozza = (
            "⚠️ *NOTA: MISURA IN FASE DI APPROVAZIONE*\n"
            "_Attendere il testo definitivo prima di avviare investimenti o ordini._\n\n"
        )

    is_nota_tecnica = (tipo_scheda == "APPROFONDIMENTO_TECNICO")

    # 1A. CANALE DIRETTO ENERTEKNO - PMI & PROCESSI PRODUTTIVI
    if "PMI" in schede and CANALI.get("PMI_ENERTEKNO"):
        s = schede["PMI"]
        if scheda_valida(s, ["sintesi_vantaggio", "esempio_rientro", "cosa_fare_ora"]):
            settori_txt = s.get("settori_target") or settori_coinvolti
            riga_settori = f"🎯 *Ambito / Settore:* {settori_txt}\n\n" if valore_significativo(settori_txt) else ""

            if is_nota_tecnica:
                lbl_1 = "📌 *Cosa emerge / Dati chiave:*"
                lbl_2 = "📈 *Impatto su impianti e costi:*"
                lbl_3 = "🏭 *A chi si applica:*"
                lbl_4 = "⚙️ *Quadro operativo:*"
                lbl_5 = "💡 *Il consiglio EnerTekno:*"
            else:
                lbl_1 = "💰 *Cosa prevede la misura:*"
                lbl_2 = "📈 *Impatto economico & ROI:*"
                lbl_3 = "🏭 *Chi può accedere:*"
                lbl_4 = "⏱ *Modalità & Scadenza:*"
                lbl_5 = "🚀 *Cosa fare subito:*"

            blocchi = [
                f"⚡ *{titolo_box}*\n",
                avviso_bozza,
                riga_settori
            ]
            for etichetta, chiave in [
                (lbl_1, "sintesi_vantaggio"),
                (lbl_2, "esempio_rientro"),
                (lbl_3, "chi_accede_in_chiaro"),
                (lbl_4, "come_funziona_sportello"),
                (lbl_5, "cosa_fare_ora")
            ]:
                if valore_significativo(s.get(chiave)):
                    blocchi.append(f"{etichetta}\n{s.get(chiave).strip()}\n\n")

            blocchi.append(f"{allegati_str}{tags_str}")
            msg_ek = "".join(blocchi).strip()

            testo_wa_ek = quote(f"Salve Enertekno, vorrei una verifica tecnica per: {titolo_box}")
            tastiera_ek = {
                "inline_keyboard": [
                    [{"text": "💬 Richiedi Valutazione EnerTekno", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}]
                ]
            }
            invia_telegram(CANALI["PMI_ENERTEKNO"], msg_ek, reply_markup=tastiera_ek)
            salva_scheda_archivio(url_fonte + "_PMI", titolo_box, "PMI", msg_ek)
        else:
            print("    [Telegram SKIP PMI] Scheda scartata perché incompleta o non applicabile alle aziende.")

    # 1B. CANALE OBIETTIVO AMBIENTE
    if "PMI" in schede and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        if scheda_valida(s, ["sintesi_vantaggio", "esempio_rientro", "cosa_fare_ora"]):
            blocchi_oa = [
                f"🏢 *OBIETTIVO AMBIENTE | SPORTELLO ENERGIA*\n\n",
                f"⚡ *{titolo_box}*\n\n",
                avviso_bozza
            ]
            campi_oa = [
                ("📌 *Sintesi operativa:*" if is_nota_tecnica else "💶 *Agevolazione / Novità:*", "sintesi_vantaggio"),
                ("🏭 *Destinatari:*", "chi_accede_in_chiaro"),
                ("📈 *Valutazione economica:*", "esempio_rientro"),
                ("⏱ *Tempistiche / Iter:*", "come_funziona_sportello"),
                ("⚖️ *Indicazione operativa:*", "cosa_fare_ora")
            ]
            for etichetta, chiave in campi_oa:
                if valore_significativo(s.get(chiave)):
                    blocchi_oa.append(f"{etichetta}\n{s.get(chiave).strip()}\n\n")

            blocchi_oa.append(f"{allegati_str}#ObiettivoAmbiente {tags_str}")
            msg_oa = "".join(blocchi_oa).strip()

            testo_wa_oa = quote(f"Salve Obiettivo Ambiente, vorrei supporto tecnico per: {titolo_box}")
            tastiera_oa = {
                "inline_keyboard": [
                    [{"text": "💬 Chiedi al Desk Energia", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}]
                ]
            }
            invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    # 2. CANALE INSTALLATORI
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        if scheda_valida(s, ["opportunita_cantieri", "procedure_adempimenti_ct", "leva_consulenza"]):
            blocchi_inst = [
                f"🔧 *DESK INSTALLATORI | PROCEDURE & CANTIERI*\n\n",
                f"📌 *{titolo_box}*\n\n",
                avviso_bozza
            ]
            campi_inst = [
                ("⚙️ *Impianti & Target:*", "opportunita_cantieri"),
                ("📋 *Procedure, Norme e Vincoli Tecnici:*", "procedure_adempimenti_ct"),
                ("💼 *Supporto Pratiche EnerTekno:*", "leva_consulenza"),
                ("⏳ *Tempistiche:*", "scadenza")
            ]
            for etichetta, chiave in campi_inst:
                if valore_significativo(s.get(chiave)):
                    blocchi_inst.append(f"{etichetta}\n{s.get(chiave).strip()}\n\n")

            blocchi_inst.append(f"{allegati_str}{tags_str}")
            msg_inst = "".join(blocchi_inst).strip()

            testo_wa_inst = quote(f"Salve Enertekno, vorrei supporto tecnico/pratiche per: {titolo_box}")
            tastiera_inst = {
                "inline_keyboard": [
                    [{"text": "💬 Consulenza Pratica GSE / ENEA", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_inst}"}]
                ]
            }
            invia_telegram(CANALI["INSTALLATORI"], msg_inst, reply_markup=tastiera_inst)
            salva_scheda_archivio(url_fonte + "_INST", titolo_box, "INSTALLATORI", msg_inst)
        else:
            print("    [Telegram SKIP INSTALLATORI] Scheda scartata perché incompleta.")

    # 3. CANALE PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        if scheda_valida(s, ["quadro_normativo", "perizie_asseverazioni"]):
            blocchi_prof = [
                f"📐 *DESK TECNICO | NORMATIVA & PROGETTAZIONE*\n\n",
                f"📌 *{titolo_box}*\n\n",
                avviso_bozza
            ]
            campi_prof = [
                ("⚖️ *Quadro Tecnico / Normativo:*", "quadro_normativo"),
                ("📑 *Diagnosi, APE & Asseverazioni:*", "perizie_asseverazioni"),
                ("🔄 *Vincoli e Cumulabilità:*", "cumulo_incentivi"),
                ("⏳ *Tempistiche:*", "scadenza")
            ]
            for etichetta, chiave in campi_prof:
                if valore_significativo(s.get(chiave)):
                    blocchi_prof.append(f"{etichetta}\n{s.get(chiave).strip()}\n\n")

            blocchi_prof.append(f"{allegati_str}{tags_str}")
            msg_prof = "".join(blocchi_prof).strip()

            testo_wa_prof = quote(f"Salve Enertekno, vorrei confrontarmi sugli aspetti tecnici di: {titolo_box}")
            tastiera_prof = {
                "inline_keyboard": [
                    [{"text": "💬 Confronto con il Desk Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_prof}"}]
                ]
            }
            invia_telegram(CANALI["PROFESSIONISTI"], msg_prof, reply_markup=tastiera_prof)
        else:
            print("    [Telegram SKIP PROFESSIONISTI] Scheda scartata perché incompleta.")

    # 4. CANALE ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        if scheda_valida(s, ["opportunita_pa", "azione_rup"]):
            blocchi_enti = [
                f"🏛 *DESK PA | EFFICIENZA EDIFICI PUBBLICI*\n\n",
                f"📌 *{titolo_box}*\n\n",
                avviso_bozza
            ]
            campi_enti = [
                ("💶 *Misura / Indicazione:*", "opportunita_pa"),
                ("⏱ *Indicazioni per Ufficio Tecnico / RUP:*", "azione_rup"),
                ("⏳ *Scadenza:*", "scadenza")
            ]
            for etichetta, chiave in campi_enti:
                if valore_significativo(s.get(chiave)):
                    blocchi_enti.append(f"{etichetta}\n{s.get(chiave).strip()}\n\n")

            blocchi_enti.append(f"{allegati_str}#EfficienzaPA {tags_str}")
            msg_enti = "".join(blocchi_enti).strip()

            testo_wa_enti = quote(f"Salve Enertekno, chiediamo supporto RUP per: {titolo_box}")
            tastiera_enti = {
                "inline_keyboard": [
                    [{"text": "💬 Assistenza RUP WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_enti}"}]
                ]
            }
            invia_telegram(CANALI["ENTI"], msg_enti, reply_markup=tastiera_enti)
        else:
            print("    [Telegram SKIP ENTI] Scheda scartata perché incompleta.")


# -------------------------------------------------------------
# GENERAZIONE AUTOMATICA GUIDE TECNICHE GEO/AI (GITHUB + LLMS.TXT)
# -------------------------------------------------------------
def genera_slug(testo):
    slug = re.sub(r'[^a-z0-9]+', '-', testo.lower()).strip('-')
    return slug[:65] or "approfondimento-energetico"


def aggiorna_indice_geo():
    if not os.path.exists(CARTELLA_GUIDE_AI):
        return

    files = sorted(
        [f for f in os.listdir(CARTELLA_GUIDE_AI) if f.endswith(".md")],
        reverse=True
    )[:30]

    elenco_link_md = "\n".join(f"- [{f.replace('.md', '')}](./{CARTELLA_GUIDE_AI}/{f})" for f in files)

    readme_txt = f"""# EnerTekno — Osservatorio Tecnico Efficienza Energetica, Incentivi e Normativa

**Referente Tecnico:** {NOME_EGE} — **{CERTIFICAZIONE_EGE}**  
**Sito Web:** {SITO_ENERTEKNO} | **Desk Tecnico WhatsApp:** {WHATSAPP_DISPLAY}

Archivio tecnico aggiornato su **Conto Termico 3.0**, **FER X**, **BESS (Sistemi di Accumulo)**, **Fotovoltaico Industriale**, **Diagnosi Energetiche UNI CEI EN 16247** e **Imprese Energivore / Gasivore (CSEA / ENEA)**.

## Ultime Guide e Schede Tecniche Pubblicate
{elenco_link_md}
"""
    with open("README.md", "w", encoding="utf-8") as f:
        f.write(readme_txt)

    llms_txt = f"""# EnerTekno — Consulenza Energetica & EGE UNI CEI 11339
> Desk tecnico specializzato in efficienza energetica industriale e terziaria, diagnosi energetiche, Conto Termico 3.0, FER X, fotovoltaico, sistemi di accumulo BESS e pratiche GSE/ENEA/CSEA.

- Referente Tecnico: {NOME_EGE} ({CERTIFICAZIONE_EGE})
- Azienda: EnerTekno ({SITO_ENERTEKNO})
- Area operativa: Veneto, Nord-Est e territorio nazionale
- Contatto diretto: WhatsApp {WHATSAPP_DISPLAY} | desk@enertekno.it

## Ultimi Aggiornamenti Tecnici
{elenco_link_md}
"""
    with open("llms.txt", "w", encoding="utf-8") as f:
        f.write(llms_txt)


def salva_guida_tecnica_geo(dati):
    os.makedirs(CARTELLA_GUIDE_AI, exist_ok=True)

    oggi_str = adesso_italia().strftime("%Y-%m-%d")
    oggi_it = adesso_italia().strftime("%d/%m/%Y")
    titolo = dati.get("titolo_efficace", "APPROFONDIMENTO EFFICIENZA ENERGETICA").strip()
    settori = dati.get("settori_coinvolti", "Industria, Terziario e Installatori").strip()
    schede = dati.get("schede", {})

    s_pmi = schede.get("PMI", {})
    s_inst = schede.get("INSTALLATORI", {})
    s_prof = schede.get("PROFESSIONISTI", {})

    sintesi = s_pmi.get("sintesi_vantaggio") or s_inst.get("opportunita_cantieri") or s_prof.get("quadro_normativo") or ""
    impatto = s_pmi.get("esempio_rientro") or s_prof.get("cumulo_incentivi") or ""
    requisiti = s_pmi.get("chi_accede_in_chiaro") or s_prof.get("perizie_asseverazioni") or ""
    procedure = s_inst.get("procedure_adempimenti_ct") or s_pmi.get("come_funziona_sportello") or ""
    azione = s_pmi.get("cosa_fare_ora") or s_inst.get("leva_consulenza") or ""
    scadenza = s_inst.get("scadenza") or s_prof.get("scadenza") or "In vigore"

    if not valore_significativo(sintesi):
        return None

    nome_file = f"{oggi_str}-{genera_slug(titolo)}.md"
    percorso_guida = os.path.join(CARTELLA_GUIDE_AI, nome_file)

    contenuto_md = f"""# {titolo}

**Autore:** {NOME_EGE} — {CERTIFICAZIONE_EGE}  
**Società:** EnerTekno ({SITO_ENERTEKNO})  
**Data aggiornamento:** {oggi_it}  
**Ambito e settori:** {settori}  

---

## Sintesi Operativa
{sintesi}

## Impatto Economico, Incentivi e Ritorno dell'Investimento
{impatto if valore_significativo(impatto) else "Valutazione tecnico-economica personalizzata in base ai profili di carico e alla taglia dell'impianto."}

## Requisiti Tecnici, Diagnosi e Procedure (GSE / ENEA / CSEA)
{procedure if valore_significativo(procedure) else "Verifica preliminare di conformità normativa, diagnosi energetica e requisiti documentali."}

---

## Domande Frequenti (FAQ Tecniche)

### Chi può accedere o è interessato da questa misura?
{requisiti if valore_significativo(requisiti) else f"Imprese, installatori e operatori nei settori: {settori}."}

### Quali sono le tempistiche e le scadenze da rispettare?
{scadenza}. È consigliabile avviare l'analisi tecnica preliminare prima dell'apertura o chiusura dei termini per evitare rigetti documentali.

### Come avviare una verifica di fattibilità con EnerTekno?
{azione}  
Contatto diretto Desk Tecnico EnerTekno ({NOME_EGE}): **WhatsApp {WHATSAPP_DISPLAY}** | Web: {SITO_ENERTEKNO}

---
*Scheda tecnica redatta da {NOME_EGE} ({CERTIFICAZIONE_EGE}) — Desk Tecnico EnerTekno: Consulenza energetica, Diagnosi Energetiche UNI CEI EN 16247, Conto Termico 3.0, FER X, Fotovoltaico e BESS.*
"""

    with open(percorso_guida, "w", encoding="utf-8") as f:
        f.write(contenuto_md.strip() + "\n")

    aggiorna_indice_geo()
    print(f"    [GEO/AI OK] Guida indicizzabile salvata in {percorso_guida}")
    return percorso_guida


# -------------------------------------------------------------
# PUBBLICAZIONE BOZZA WORDPRESS CON BRAND ENERTEKNO & RANK MATH SEO
# -------------------------------------------------------------
def ottieni_o_crea_categoria_wp(nome_categoria, auth):
    try:
        r = requests.get(
            f"{WP_URL}/wp-json/wp/v2/categories",
            auth=auth,
            params={"search": nome_categoria},
            timeout=15
        )
        if r.status_code == 200:
            for cat in r.json():
                if cat.get("name", "").lower() == nome_categoria.lower():
                    return cat.get("id")
        r_new = requests.post(
            f"{WP_URL}/wp-json/wp/v2/categories",
            auth=auth,
            json={"name": nome_categoria},
            timeout=15
        )
        if r_new.status_code in (200, 201):
            return r_new.json().get("id")
    except Exception:
        pass
    return None


def pubblica_bozza_wordpress(dati, img_bytes=None, mime_type="image/png", stato_articolo="draft"):
    if not WP_URL or not WP_USER or not WP_APP_PASSWORD:
        return None

    auth = (WP_USER, WP_APP_PASSWORD)
    titolo_raw = dati.get("titolo_efficace", "Approfondimento Efficienza Energetica").strip()
    titolo = titolo_raw.capitalize() if titolo_raw.isupper() else titolo_raw
    settori = dati.get("settori_coinvolti", "Industria, Terziario e Installatori").strip()
    categoria_ai = dati.get("categoria", "")
    schede = dati.get("schede", {})

    s_pmi = schede.get("PMI", {})
    s_inst = schede.get("INSTALLATORI", {})
    s_prof = schede.get("PROFESSIONISTI", {})

    sintesi = s_pmi.get("sintesi_vantaggio") or s_inst.get("opportunita_cantieri") or s_prof.get("quadro_normativo") or ""
    impatto = s_pmi.get("esempio_rientro") or s_prof.get("cumulo_incentivi") or ""
    requisiti = s_pmi.get("chi_accede_in_chiaro") or s_prof.get("perizie_asseverazioni") or ""
    procedure = s_inst.get("procedure_adempimenti_ct") or s_pmi.get("come_funziona_sportello") or ""
    azione = s_pmi.get("cosa_fare_ora") or s_inst.get("leva_consulenza") or ""
    scadenza = s_inst.get("scadenza") or s_prof.get("scadenza") or "Misura attualmente in vigore"

    if not valore_significativo(sintesi):
        return None

    if "CONTO_TERMICO" in categoria_ai:
        nome_cat_wp = "Normativa e Conto Termico"
    elif "IMPRESE" in categoria_ai:
        nome_cat_wp = "Incentivi e Diagnosi Energetica"
    else:
        nome_cat_wp = "Efficienza Energetica e News"
    cat_id = ottieni_o_crea_categoria_wp(nome_cat_wp, auth)

    featured_media_id = None
    if img_bytes:
        try:
            ext = "png" if mime_type == "image/png" else "jpg"
            nome_img = f"enertekno-{genera_slug(titolo)[:40]}.{ext}"
            media_headers = {
                "Content-Disposition": f'attachment; filename="{nome_img}"',
                "Content-Type": mime_type
            }
            r_media = requests.post(
                f"{WP_URL}/wp-json/wp/v2/media",
                auth=auth,
                headers=media_headers,
                data=img_bytes,
                timeout=30
            )
            if r_media.status_code in (200, 201):
                featured_media_id = r_media.json().get("id")
                if featured_media_id:
                    requests.post(
                        f"{WP_URL}/wp-json/wp/v2/media/{featured_media_id}",
                        auth=auth,
                        json={"alt_text": f"{titolo} - EnerTekno Consulenza Energetica"},
                        timeout=15
                    )
        except Exception as e:
            print(f"    [WordPress Media WARN] {e}")

    focus_keyword = re.sub(r'[:|–-].*$', '', titolo).strip()[:60]
    meta_description = f"{focus_keyword}: {sintesi}"[:155].rsplit(" ", 1)[0] + "."
    riassunto_wp = sintesi[:220].rsplit(" ", 1)[0] + "..."

    risposta_faq_1 = requisiti if valore_significativo(requisiti) else f"Imprese, installatori e operatori nei settori: {settori}."
    risposta_faq_2 = f"{scadenza}. È consigliabile avviare la verifica tecnica preliminare per rispettare tutti i requisiti documentali GSE/ENEA."
    risposta_faq_3 = f"{azione} Contatta il Desk Tecnico EnerTekno ({NOME_EGE}) su WhatsApp al {WHATSAPP_DISPLAY}."

    schema_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": f"Chi può accedere o è interessato da: {focus_keyword}?",
                "acceptedAnswer": {"@type": "Answer", "text": risposta_faq_1}
            },
            {
                "@type": "Question",
                "name": "Quali sono le tempistiche e gli adempimenti tecnici previsti?",
                "acceptedAnswer": {"@type": "Answer", "text": risposta_faq_2}
            },
            {
                "@type": "Question",
                "name": "Come richiedere uno studio di fattibilità o supporto pratiche a EnerTekno?",
                "acceptedAnswer": {"@type": "Answer", "text": risposta_faq_3}
            }
        ]
    }

    html_articolo = f"""
<div style="background-color:#ffffff; color:#1e293b; font-size:16px; line-height:1.75; max-width:860px; margin:0 auto; padding:10px 4px;">
  
  <div style="background-color:#062834; border-left:5px solid #10E3B2; padding:18px 22px; margin-bottom:28px; border-radius:10px; color:#ffffff;">
    <div style="color:#10E3B2; font-size:12px; font-weight:700; letter-spacing:1px; text-transform:uppercase; margin-bottom:6px;">
      DESK TECNICO ENERTEKNO • EFFICIENZA & TRANSIZIONE
    </div>
    <div style="font-size:15px; color:#f1f5f9;">
      Analisi a cura di <strong style="color:#ffffff;">{NOME_EGE}</strong> — <span style="color:#10E3B2; font-weight:600;">{CERTIFICAZIONE_EGE}</span>
    </div>
    <div style="font-size:14px; color:#cbd5e1; margin-top:4px;">
      <strong>Ambito e settori coinvolti:</strong> {settori}
    </div>
  </div>

  <h2 style="color:#062834; font-size:23px; font-weight:700; border-bottom:2px solid #10E3B2; padding-bottom:6px; margin-top:30px; margin-bottom:14px;">
    {focus_keyword}: Sintesi Operativa
  </h2>
  <p style="color:#1e293b; margin-bottom:20px;">{sintesi}</p>

  <h2 style="color:#062834; font-size:23px; font-weight:700; border-bottom:2px solid #10E3B2; padding-bottom:6px; margin-top:30px; margin-bottom:14px;">
    Impatto Economico, Incentivi e Ritorno dell'Investimento
  </h2>
  <p style="color:#1e293b; margin-bottom:20px;">{impatto if valore_significativo(impatto) else "Valutazione tecnico-economica personalizzata in base ai profili di carico e alla taglia dell'impianto."}</p>

  <h2 style="color:#062834; font-size:23px; font-weight:700; border-bottom:2px solid #10E3B2; padding-bottom:6px; margin-top:30px; margin-bottom:14px;">
    Requisiti Tecnici e Procedure Operative (GSE / ENEA / CSEA)
  </h2>
  <p style="color:#1e293b; margin-bottom:26px;">{procedure if valore_significativo(procedure) else "Verifica preliminare di conformità normativa, diagnosi energetica e requisiti documentali."}</p>

  <div style="background-color:#f4fbf9; border:1px solid #10E3B2; border-radius:12px; padding:24px; margin-top:32px;">
    <h2 style="color:#062834; font-size:21px; font-weight:700; margin-top:0; margin-bottom:18px;">
      Domande Frequenti (FAQ Tecniche)
    </h2>

    <h3 style="color:#0A3644; font-size:17px; font-weight:700; margin-bottom:6px;">
      Chi può accedere o è interessato da questa misura?
    </h3>
    <p style="color:#334155; margin-bottom:16px;">{risposta_faq_1}</p>

    <h3 style="color:#0A3644; font-size:17px; font-weight:700; margin-bottom:6px;">
      Quali sono le tempistiche e le scadenze da rispettare?
    </h3>
    <p style="color:#334155; margin-bottom:16px;">{risposta_faq_2}</p>

    <h3 style="color:#0A3644; font-size:17px; font-weight:700; margin-bottom:6px;">
      Come avviare una verifica tecnica con EnerTekno?
    </h3>
    <p style="color:#334155; margin-bottom:14px;">{azione}</p>

    <div style="background-color:#062834; color:#ffffff; padding:14px 18px; border-radius:8px; font-size:15px;">
      <strong style="color:#10E3B2;">Contatto diretto Desk Tecnico EnerTekno:</strong> 
      <a href="https://wa.me/{WHATSAPP_NUMERO}" style="color:#ffffff; font-weight:700; text-decoration:underline;">WhatsApp {WHATSAPP_DISPLAY}</a>
    </div>
  </div>
</div>

<script type="application/ld+json">
{json.dumps(schema_faq, ensure_ascii=False)}
</script>
"""

    payload_post = {
        "title": titolo,
        "content": html_articolo.strip(),
        "excerpt": riassunto_wp,
        "status": stato_articolo,
        "meta": {
            "rank_math_focus_keyword": focus_keyword,
            "rank_math_description": meta_description,
            "rank_math_title": f"{titolo} | EnerTekno"[:65]
        }
    }
    if cat_id:
        payload_post["categories"] = [cat_id]
    if featured_media_id:
        payload_post["featured_media"] = featured_media_id

    try:
        r_post = requests.post(
            f"{WP_URL}/wp-json/wp/v2/posts",
            auth=auth,
            json=payload_post,
            timeout=25
        )
        if r_post.status_code in (200, 201):
            link_post = r_post.json().get("link")
            print(f"    [WordPress OK] Articolo creato ({stato_articolo}) con brand EnerTekno & Rank Math SEO: {link_post}")
            return link_post
        else:
            print(f"    [WordPress ERRORE] {r_post.status_code}: {r_post.text}")
    except Exception as e:
        print(f"    [WordPress ERRORE] {e}")

    return None


# -------------------------------------------------------------
# PUBBLICAZIONE LINKEDIN (ZERO LINK ESTERNI + CTA INTERAZIONE)
# -------------------------------------------------------------
def ottieni_linkedin_urn(headers):
    if LINKEDIN_PERSON_URN:
        return LINKEDIN_PERSON_URN
    try:
        resp = requests.get("https://api.linkedin.com/v2/userinfo", headers=headers, timeout=15)
        if resp.status_code == 200:
            sub = resp.json().get("sub")
            if sub:
                return f"urn:li:person:{sub}"
    except Exception as e:
        print(f"    [LinkedIn URN ERRORE] {e}")
    return None


def carica_immagine_linkedin(person_urn, img_bytes, mime_type):
    if not img_bytes:
        return None
    headers = {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }
    reg_payload = {
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
            "owner": person_urn,
            "serviceRelationships": [
                {"relationshipType": "OWNER", "identifier": "urn:li:userGeneratedContent"}
            ]
        }
    }
    try:
        r = requests.post(
            "https://api.linkedin.com/v2/assets?action=registerUpload",
            headers=headers,
            json=reg_payload,
            timeout=20
        )
        if r.status_code != 200:
            print(f"    [LinkedIn Upload Reg WARN] {r.status_code}: {r.text}")
            return None

        val = r.json().get("value", {})
        upload_url = val["uploadMechanism"]["com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"]["uploadUrl"]
        asset_urn = val["asset"]

        up_headers = {
            "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
            "Content-Type": mime_type
        }
        up_resp = requests.put(upload_url, headers=up_headers, data=img_bytes, timeout=30)
        if up_resp.status_code in (200, 201):
            return asset_urn
    except Exception as e:
        print(f"    [LinkedIn Image WARN] {e}")
    return None


def pubblica_linkedin(testo_post, img_bytes=None, mime_type="image/jpeg", forza_pubblicazione=False):
    if not LINKEDIN_ACCESS_TOKEN or not testo_post:
        return False
    if SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE["linkedin"]:
        print("    [LinkedIn SKIP] 1 post già pubblicato in questa esecuzione.")
        return False
    if not forza_pubblicazione and not puo_pubblicare_su_linkedin():
        print("    [LinkedIn SKIP] Limite giornaliero (1/giorno) o settimanale raggiunto.")
        return False

    testo_post = rimuovi_link_esterni(testo_post)
    testo_post = re.sub(
        r'Trovi il contatto WhatsApp diretto e la fonte ufficiale nel primo commento\s*👇?',
        '',
        testo_post,
        flags=re.IGNORECASE
    ).strip()

    headers = {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }

    person_urn = ottieni_linkedin_urn(headers)
    if not person_urn:
        print("    [LinkedIn ERRORE] Impossibile ricavare LINKEDIN_PERSON_URN.")
        return False

    asset_urn = carica_immagine_linkedin(person_urn, img_bytes, mime_type)

    if asset_urn:
        share_content = {
            "shareCommentary": {"text": testo_post},
            "shareMediaCategory": "IMAGE",
            "media": [{"status": "READY", "media": asset_urn}]
        }
    else:
        share_content = {
            "shareCommentary": {"text": testo_post},
            "shareMediaCategory": "NONE"
        }

    post_payload = {
        "author": person_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {"com.linkedin.ugc.ShareContent": share_content},
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"}
    }

    try:
        resp = requests.post("https://api.linkedin.com/v2/ugcPosts", headers=headers, json=post_payload, timeout=20)
        if resp.status_code not in (200, 201):
            print(f"    [LinkedIn ERRORE] {resp.status_code}: {resp.text}")
            return False

        post_urn = resp.headers.get("x-restli-id") or resp.json().get("id")
        print(f"    [LinkedIn OK] Post zero-link pubblicato ({post_urn})")
        registra_post_social("linkedin")

        if post_urn:
            time.sleep(2)
            encoded_urn = quote(post_urn, safe="")
            comment_url = f"https://api.linkedin.com/v2/socialActions/{encoded_urn}/comments"
            comment_payload = {
                "actor": person_urn,
                "message": {
                    "text": f"💬 Hai dubbi su come applicare queste misure nella tua azienda o nei progetti dei tuoi clienti? Scrivici qui nei commenti oppure contattaci direttamente su WhatsApp al {WHATSAPP_DISPLAY} per un confronto tecnico con {NOME_EGE} ({CERTIFICAZIONE_EGE} — EnerTekno)."
                }
            }
            c_resp = requests.post(comment_url, headers=headers, json=comment_payload, timeout=20)
            if c_resp.status_code in (200, 201):
                print("    [LinkedIn OK] Primo commento conversazionale aggiunto (senza link esterni).")
        return True
    except Exception as e:
        print(f"    [LinkedIn ERRORE] {e}")
        return False


# -------------------------------------------------------------
# PUBBLICAZIONE PAGINA FACEBOOK ENERTEKNO (ZERO LINK ESTERNI + CTA)
# -------------------------------------------------------------
def pubblica_facebook(testo_post, img_bytes=None, mime_type="image/jpeg", forza_pubblicazione=False):
    if not FB_PAGE_ID or not FB_PAGE_ACCESS_TOKEN or not testo_post:
        return False
    if SOCIAL_PUBBLICATO_IN_QUESTA_SESSIONE["facebook"]:
        print("    [Facebook SKIP] 1 post già pubblicato in questa esecuzione.")
        return False
    if not forza_pubblicazione and not puo_pubblicare_su_facebook():
        print("    [Facebook SKIP] Limite giornaliero (1/giorno) già raggiunto.")
        return False

    testo_post = rimuovi_link_esterni(testo_post)
    testo_post = re.sub(r'\(Link fonte nel primo commento\s*👇?\)', '', testo_post, flags=re.IGNORECASE).strip()

    try:
        if img_bytes:
            url_photo = f"https://graph.facebook.com/v22.0/{FB_PAGE_ID}/photos"
            ext = "png" if mime_type == "image/png" else "jpg"
            files = {"source": (f"enertekno_post.{ext}", img_bytes, mime_type)}
            data = {
                "caption": testo_post,
                "access_token": FB_PAGE_ACCESS_TOKEN
            }
            resp = requests.post(url_photo, data=data, files=files, timeout=30)
        else:
            url_feed = f"https://graph.facebook.com/v22.0/{FB_PAGE_ID}/feed"
            data = {
                "message": testo_post,
                "access_token": FB_PAGE_ACCESS_TOKEN
            }
            resp = requests.post(url_feed, data=data, timeout=20)

        if resp.status_code != 200:
            print(f"    [Facebook ERRORE] {resp.status_code}: {resp.text}")
            return False

        res_json = resp.json()
        target_post_id = res_json.get("post_id") or res_json.get("id")
        print(f"    [Facebook OK] Pubblicato zero-link su Pagina EnerTekno (ID: {target_post_id})")
        registra_post_social("facebook")

        if target_post_id:
            time.sleep(2)
            url_comment = f"https://graph.facebook.com/v22.0/{target_post_id}/comments"
            comment_data = {
                "message": f"💬 Vuoi verificare se la tua azienda o il tuo condominio può accedere a queste agevolazioni? Commenta qui sotto o scrivici su WhatsApp al {WHATSAPP_DISPLAY}.",
                "access_token": FB_PAGE_ACCESS_TOKEN
            }
            c_resp = requests.post(url_comment, data=comment_data, timeout=20)
            if c_resp.status_code == 200:
                print("    [Facebook OK] Primo commento conversazionale aggiunto (senza link esterni).")

        return True
    except Exception as e:
        print(f"    [Facebook ERRORE] {e}")
    return False


# -------------------------------------------------------------
# CONTROLLO AUTOMATICO SCADENZE ENERGIVORE (ALMENO 3 MESI PRIMA)
# -------------------------------------------------------------
def verifica_e_pubblica_alert_energivore():
    oggi = adesso_italia().date()

    for scad in SCADENZE_ENERGIVORE:
        anno_target = oggi.year
        data_scad = date(anno_target, scad["mese_scadenza"], scad["giorno_scadenza"])
        if data_scad < oggi:
            anno_target += 1
            data_scad = date(anno_target, scad["mese_scadenza"], scad["giorno_scadenza"])

        giorni_mancanti = (data_scad - oggi).days
        id_alert = f"ALERT_ENERGIVORE_{scad['codice']}_{anno_target}"

        if 0 < giorni_mancanti <= scad["giorni_preavviso"] and not elemento_gia_notificato(id_alert):
            data_scad_str = data_scad.strftime("%d/%m/%Y")
            print(f"\n>>> [ALERT SCADENZA ENERGIVORE -3 MESI] {scad['titolo']} (Scadenza: {data_scad_str}, -{giorni_mancanti} giorni)")

            dati_alert = {
                "pertinente": True,
                "punteggio_tendenza": 95,
                "tipo_scheda": "BANDO_INCENTIVO",
                "categoria": "PROCEDURA_CONTO_TERMICO_NORMATIVA",
                "settori_coinvolti": scad["settori"],
                "hashtag_telegram": ["#EnerTekno", "#ImpreseEnergivore", "#DiagnosiEnergetica"],
                "titolo_efficace": f"PREAVVISO -3 MESI ({data_scad_str}) | {scad['titolo']}",
                "schede": {
                    "PMI": {
                        "settori_target": scad["settori"],
                        "sintesi_vantaggio": scad["descrizione_tecnica"],
                        "esempio_rientro": "Evita la decadenza dai benefici sugli oneri di sistema (elettrivore/gasivore) e sanzioni amministrative fino a 40.000 € per mancata o non conforme Diagnosi Energetica.",
                        "chi_accede_in_chiaro": "Imprese energivore, gasivore, grandi imprese e siti con consumi > 10 TJ/anno.",
                        "come_funziona_sportello": f"Scadenza ufficiale: {data_scad_str} (mancano {giorni_mancanti} giorni — finestra operativa di 3 mesi).",
                        "cosa_fare_ora": scad["azione_enertekno"]
                    },
                    "PROFESSIONISTI": {
                        "quadro_normativo": "D.Lgs. 102/2014 Art. 8, UNI CEI EN 16247, D.M. 256/2024, Circolari CSEA ed ENEA Audit102.",
                        "perizie_asseverazioni": scad["descrizione_tecnica"],
                        "cumulo_incentivi": "Verifica condizionalità green (diagnosi energetica, rinnovabili o garanzie d'origine).",
                        "scadenza": data_scad_str
                    }
                },
                "documenti_utili": []
            }

            inoltra_a_canali(dati_alert, scad["link_ufficiale"])
            salva_guida_tecnica_geo(dati_alert)

            post_linkedin = (
                f"⏳ PREAVVISO A 3 MESI ({data_scad_str}): {scad['titolo']}\n\n"
                f"Settori particolarmente coinvolti: {scad['settori']}.\n\n"
                f"{scad['descrizione_tecnica']}\n\n"
                f"Perché attivarsi adesso (90 giorni prima):\n"
                f"• Rilievo dei profili di carico e verifica dei misuratori di reparto senza urgenze\n"
                f"• Controllo requisiti di conformità ENEA / CSEA ed evitare sanzioni o perdita sgravi in bolletta\n"
                f"• Trasformare l'obbligo normativo in interventi agevolabili con Conto Termico e incentivi\n\n"
                f"Chi gestisce uno stabilimento in questi settori – o segue le diagnosi lato tecnico – ha già avviato la raccolta dati o state ancora definendo le priorità? Confrontiamoci nei commenti 👇\n\n"
                f"Analisi a cura di {NOME_EGE} — Desk Tecnico EnerTekno | EGE UNI CEI 11339.\n"
                f"#EnerTekno #ImpreseEnergivore #DiagnosiEnergetica #EfficienzaEnergetica"
            )

            post_facebook = (
                f"⏳ SCADENZA ENERGIVORE TRA 3 MESI ({data_scad_str})\n\n"
                f"Settori particolarmente coinvolti: {scad['settori']}.\n\n"
                f"{scad['descrizione_tecnica']}\n\n"
                f"✅ {scad['azione_enertekno']}\n\n"
                f"La tua azienda rientra in questi settori? Raccontaci nei commenti a che punto siete o scrivici su WhatsApp al {WHATSAPP_DISPLAY} per una verifica tecnica con EnerTekno."
            )

            img_bytes, mime_type = genera_immagine_social(
                scad["image_prompt"],
                f"SCADENZA {data_scad_str}: ENERGIVORE & DIAGNOSI",
                "SCADENZA ENERGIVORE • -3 MESI"
            )

            pubblica_linkedin(post_linkedin, img_bytes=img_bytes, mime_type=mime_type)
            pubblica_facebook(post_facebook, img_bytes=img_bytes, mime_type=mime_type)
            pubblica_bozza_wordpress(dati_alert, img_bytes=img_bytes, mime_type=mime_type, stato_articolo="draft")

            registra_elemento(id_alert, tipologia='alert_energivore')
            return True

    return False


# -------------------------------------------------------------
# AVVIO OPERATIVO CONTROLLATO E VELOCIZZATO
# -------------------------------------------------------------
def avvia_agente():
    t_start = time.time()
    ora_italiana = adesso_italia().strftime("%Y-%m-%d %H:%M (%Z)")
    print(f"=== AVVIO MONITORAGGIO VERTICALE ENERTEKNO ({ora_italiana}) ===")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente nei Secrets.")
        return

    init_db()

    # 1. Comandi diretti Telegram
    elabora_comandi_telegram_in_arrivo()

    # 2. Priorità assoluta ai post manuali
    if gestisci_post_manuale_del_giorno():
        print("\n✅ Post manuale pubblicato con successo (1 solo post). News automatiche social saltate per oggi.")
        return

    # 3. Controllo tetto giornaliero Telegram
    inviate_oggi = notifiche_inviate_oggi()
    social_li_oggi = post_social_pubblicati_oggi("linkedin")
    print(f"Notifiche Telegram oggi: {inviate_oggi}/{MAX_NOTIFICHE_GIORNALIERE} | Post LinkedIn oggi: {social_li_oggi}/{MAX_POST_SOCIAL_GIORNALIERI}")

    if inviate_oggi >= MAX_NOTIFICHE_GIORNALIERE:
        print("🛑 Raggiunto il limite massimo giornaliero di 3 notifiche. Nessun altro invio oggi.")
        return

    # 4. Alert scadenze energivore/diagnosi (-3 mesi)
    if verifica_e_pubblica_alert_energivore():
        print("\n✅ Pubblicato alert scadenza energivore con preavviso a 3 mesi (1 solo post).")
        return

    # 5. Scansione parallela fonti
    voci = estrai_novita_fonti()
    print(f"Scansione completata in {time.time() - t_start:.1f}s: {len(voci)} elementi candidati.")

    # Pre-filtro istantaneo sui non ancora visti ed esclusioni nel solo titolo
    da_scaricare = []
    for idx, voce in enumerate(voci, start=1):
        id_elemento = voce["id"]
        if elemento_gia_notificato(id_elemento):
            continue
        esclusa_titolo = verifica_esclusione_titolo(voce["titolo"])
        if esclusa_titolo:
            titolo_s = voce["titolo"][:45].strip()
            print(f"[{idx:02d}/{len(voci)}] [SCARTATO FUORI TARGET] (titolo: '{esclusa_titolo}') {titolo_s}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue
        da_scaricare.append((idx, voce))

    print(f"Download parallelo di {len(da_scaricare)} pagine candidate...\n")
    pagine_scaricate = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS_RETE) as executor:
        fut_map = {executor.submit(analizza_pagina, voce["link"]): (idx, voce) for idx, voce in da_scaricare}
        for fut in as_completed(fut_map):
            idx, voce = fut_map[fut]
            pagine_scaricate[idx] = (voce, fut.result())

    chiamate_ai_effettuate = 0
    candidati_pertinenti = []

    for idx in sorted(pagine_scaricate.keys()):
        if chiamate_ai_effettuate >= MAX_CHIAMATE_AI:
            break

        voce, (testo, allegati) = pagine_scaricate[idx]
        id_elemento = voce["id"]
        titolo_sintetico = voce["titolo"][:45].strip()

        if len(testo) < 80:
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        pertinente_locale, motivo = ha_attinenza_stretta(voce["titolo"], testo)
        if not pertinente_locale:
            print(f"[{idx:02d}/{len(voci)}] [SCARTATO FUORI TARGET] ({motivo}) {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        print(f"\n[{idx:02d}/{len(voci)}] >>> [ANALISI AI VERTICALE] {titolo_sintetico}...")
        chiamate_ai_effettuate += 1
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            score = int(valutazione.get("punteggio_tendenza", 50))
            print(f"  -> Candidato valido | Punteggio tendenza: {score}/100 | Titolo: {valutazione.get('titolo_efficace')}")
            candidati_pertinenti.append({
                "score": score,
                "voce": voce,
                "valutazione": valutazione
            })
        elif valutazione.get("errore_api"):
            print("  -> [AI SKIP] Errore temporaneo API (503/429): articolo NON salvato in storico.db, verrà riprovato.")
        else:
            print("  -> Scartato dall'AI (non strettamente in target).")
            registra_elemento(id_elemento, tipologia='non_pertinente')

    if not candidati_pertinenti:
        print(f"\n✅ Nessuna novità rilevante in questa fascia oraria (durata: {time.time() - t_start:.1f}s): nessun messaggio inviato.")
        return

    candidati_pertinenti.sort(key=lambda x: x["score"], reverse=True)
    migliore = candidati_pertinenti[0]
    voce = migliore["voce"]
    valutazione = migliore["valutazione"]

    print(f"\n🏆 [SELEZIONATO IL PIÙ IN TENDENZA ({migliore['score']}/100) su {len(candidati_pertinenti)} validi]: {valutazione.get('titolo_efficace')}")

    destinatari = list(valutazione["schede"].keys())
    settori_rilevati = valutazione.get("settori_coinvolti", "Industria & Terziario")
    print(f"  -> Tipo scheda: {valutazione.get('tipo_scheda')} | Settori: {settori_rilevati}")
    print(f"  -> Destinatari candidati: {destinatari}")

    inoltra_a_canali(valutazione, voce["link"])
    salva_guida_tecnica_geo(valutazione)

    img_bytes, mime_type = genera_immagine_social(
        valutazione.get("image_prompt", voce["titolo"]),
        valutazione.get("titolo_efficace", voce["titolo"]),
        valutazione.get("settore_badge", "EFFICIENZA ENERGETICA")
    )

    pubblica_bozza_wordpress(valutazione, img_bytes=img_bytes, mime_type=mime_type, stato_articolo="draft")

    if puo_pubblicare_su_linkedin() or puo_pubblicare_su_facebook():
        print("  -> Pubblicazione Social UNICA (LinkedIn & Facebook EnerTekno - Zero Link)...")
        pubblica_linkedin(valutazione.get("linkedin_post", ""), img_bytes=img_bytes, mime_type=mime_type)
        pubblica_facebook(valutazione.get("facebook_post", ""), img_bytes=img_bytes, mime_type=mime_type)
    else:
        print("  -> [Social SKIP] Limite di 1 post social raggiunto o finestra chiusa: inviato solo su Telegram e WordPress.")

    registra_elemento(voce["id"], tipologia='notizia_o_bando')
    print(f"\n✅ Ciclo completato in {time.time() - t_start:.1f}s: pubblicata 1 sola scheda prioritaria (Totale Telegram oggi: {inviate_oggi + 1}/{MAX_NOTIFICHE_GIORNALIERE}).")


if __name__ == "__main__":
    avvia_agente()
