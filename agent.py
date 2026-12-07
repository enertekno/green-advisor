import os
import re
import io
import time
import json
import shutil
import sqlite3
import random
import textwrap
import requests
import feedparser
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from urllib.parse import quote, urlparse, urlunparse, urljoin
from google import genai
from google.genai import types
from datetime import datetime, timedelta, date

# -------------------------------------------------------------
# CONFIGURAZIONE CANALI E CONTATTI
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
WHATSAPP_NUMERO = "393517591236"

CANALI = {
    "PMI_ENERTEKNO": "-1004401878723",          # Canale Diretto Enertekno
    "OBIETTIVO_AMBIENTE": "-1004296691972",     # Sportello Obiettivo Ambiente
    "INSTALLATORI": "-1004405148343",           # Installatori Tech (Conto Termico & Agevolazioni)
    "PROFESSIONISTI": "-1004334924733",         # Professionisti & Consulenti
    "ENTI": "-1004352243891"                    # Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

LINKEDIN_ACCESS_TOKEN = (os.getenv("LINKEDIN_ACCESS_TOKEN") or "").strip()
LINKEDIN_PERSON_URN = (os.getenv("LINKEDIN_PERSON_URN") or "").strip()

FB_PAGE_ID = (os.getenv("FB_PAGE_ID") or "").strip()
FB_PAGE_ACCESS_TOKEN = (os.getenv("FB_PAGE_ACCESS_TOKEN") or "").strip()

MODELLI_DISPONIBILI = [
    "gemini-2.5-flash",
    "gemini-3.8-flash"
]

MAX_NOTIFICHE_GIORNALIERE = 3  # 1 alle 08:30, 1 alle 12:00, 1 alle 17:30 (Telegram)
MAX_POST_SOCIAL_GIORNALIERI = 1  # Massimo 1 post al giorno su LinkedIn e Facebook
MAX_POST_LINKEDIN_SETTIMANALI = 4  # Massimo 4 post su LinkedIn negli ultimi 7 giorni

CARTELLA_POST_MANUALI = "manual_posts"
CARTELLA_POST_PUBBLICATI = "published"

# -------------------------------------------------------------
# SETTORI TARGET VERTICALI ENERTEKNO
# -------------------------------------------------------------
SETTORI_VERTICALI = [
    "Agroalimentare (pastifici, industria alimentare, industria dolciaria, industria avicola, trasformazione)",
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
# PRE-FILTRI TEMATICI STRETTI & BLACKLIST INFRASTRUTTURE
# -------------------------------------------------------------
PAROLE_CORE_ENERGIA = [
    "efficienza energetica", "transizione energetica", "bess",
    "fotovolt", "pompa di calore", "pompe di calore", "conto termico",
    "processi produttivi", "processo produttivo", "diagnosi energetica",
    "accumulo", "batterie", "storage", "transizione 5.0", "cer",
    "comunità energet", "cogeneraz", "recupero termico", "inverter",
    "bems", "auditing energetico", "uni cei en 16247", "ecobonus",
    "detrazioni fiscali", "detrazione", "rinnovabil", "energivor", "gasivor"
]

PAROLE_CONTESTO_NORMATIVO = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "legge di bilancio", "manovra", "voucher", "cciaa", "camera di commercio",
    "circolare", "regole operative", "portaltermico", "gse", "enea",
    "arera", "csea", "norma cei", "norma uni", "delibera", "dgr", "scadenza"
]

PAROLE_ESCLUSIONE = [
    "infrastruttur", "autostrad", "ferrovi", "stradal", "ponte", "viadotto",
    "porto", "aeroporto", "trasporto pubblico", "metropolitana", "ciclovia",
    "fogna", "fognatur", "acquedotto", "dissesto idrogeologico", "lavori stradali",
    "asfaltatura", "rotatoria", "galleria", "viabilità", "edilizia scolastica",
    "marchi+", "disegni+", "brevetti+", "startup innovativa", "voucher connettività",
    "borse di studio", "concorso pubblico", "assunzione", "graduatoria personale"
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
    c.execute("""
        CREATE TABLE IF NOT EXISTS log_social (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            piattaforma TEXT,
            data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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

def post_social_oggi(piattaforma="linkedin"):
    """Conta quanti post sono già stati pubblicati oggi sulla piattaforma indicata."""
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    inizio_giornata = datetime.now().strftime('%Y-%m-%d 00:00:00')
    c.execute("""
        SELECT COUNT(*) FROM log_social
        WHERE piattaforma = ? AND data_inserimento >= ?
    """, (piattaforma, inizio_giornata))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio

def puo_pubblicare_su_linkedin():
    """Massimo 1 post oggi su LinkedIn E massimo 4 negli ultimi 7 giorni."""
    if post_social_oggi("linkedin") >= MAX_POST_SOCIAL_GIORNALIERI:
        return False

    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    sette_giorni_fa = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    c.execute("""
        SELECT COUNT(*) FROM log_social
        WHERE piattaforma = 'linkedin' AND data_inserimento >= ?
    """, (sette_giorni_fa,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio < MAX_POST_LINKEDIN_SETTIMANALI

def puo_pubblicare_su_facebook():
    """Massimo 1 post oggi su Facebook."""
    return post_social_oggi("facebook") < MAX_POST_SOCIAL_GIORNALIERI

def registra_post_social(piattaforma):
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    c.execute("INSERT INTO log_social (piattaforma) VALUES (?)", (piattaforma,))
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

# -------------------------------------------------------------
# GENERAZIONE IMMAGINE PER I POST SOCIAL (IMAGEN + FALLBACK CARD)
# -------------------------------------------------------------
def genera_card_grafica_fallback(titolo_box, etichetta_settore="ENERTEKNO • NEWS"):
    """Genera una card grafica professionale 1200x675 con branding EnerTekno e settore verticale."""
    w, h = 1200, 675
    img = Image.new("RGB", (w, h), color=(13, 35, 58))
    draw = ImageDraw.Draw(img)

    for y in range(h):
        r = int(12 + (y / h) * 8)
        g = int(34 + (y / h) * 48)
        b = int(58 + (y / h) * 26)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    draw.rectangle([0, 0, 22, h], fill=(38, 194, 129))
    badge_text = f"ENERTEKNO • {etichetta_settore.upper()}"[:48]
    badge_w = min(1100, max(360, len(badge_text) * 17 + 45))
    draw.rectangle([70, 65, 70 + badge_w, 118], fill=(38, 194, 129))

    try:
        font_badge = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 23)
        font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 46)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
    except Exception:
        font_badge = ImageFont.load_default()
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((88, 78), badge_text, fill=(10, 30, 45), font=font_badge)

    righe = textwrap.wrap(titolo_box.upper(), width=35)[:5]
    y_text = 165
    for riga in righe:
        draw.text((70, y_text), riga, fill=(255, 255, 255), font=font_title)
        y_text += 64

    draw.line([(70, 540), (1130, 540)], fill=(60, 110, 130), width=2)
    draw.text(
        (70, 568),
        f"Efficienza Energetica • Fotovoltaico • BESS • Diagnosi   |   WhatsApp +{WHATSAPP_NUMERO}",
        fill=(185, 235, 210),
        font=font_sub
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def genera_immagine_social(prompt_immagine, titolo_box, etichetta_settore="EFFICIENZA ENERGETICA"):
    """Genera un'immagine 16:9 tramite Imagen 3; se non disponibile crea la card grafica EnerTekno."""
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt_completo = (
            f"Editorial corporate photography for an Italian renewable energy and industrial energy efficiency company: "
            f"{prompt_immagine}. Clean daylight industrial/commercial architectural style, high resolution, "
            f"photorealistic, no text, no logos, no watermarks."
        )
        result = client.models.generate_images(
            model="imagen-3.0-generate-002",
            prompt=prompt_completo,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                output_mime_type="image/jpeg",
                aspect_ratio="16:9"
            )
        )
        if result.generated_images:
            print("    [Immagine AI OK] Grafica generata con Imagen 3.")
            return result.generated_images[0].image.image_bytes, "image/jpeg"
    except Exception as e:
        print(f"    [Immagine AI WARN] Uso card grafica EnerTekno di fallback ({e})")

    return genera_card_grafica_fallback(titolo_box, etichetta_settore), "image/png"

# -------------------------------------------------------------
# GESTIONE POST MANUALI DA CARTELLA manual_posts/YYYY-MM-DD.md
# -------------------------------------------------------------
def leggi_e_analizza_post_manuale(filepath):
    """
    Legge un file markdown da manual_posts/YYYY-MM-DD.md.
    Supporta metadati opzionali in cima al file tra --- e ---:
    ---
    titolo_card: INCENTIVI 2027: IPERAMMORTAMENTO VS CONTO TERMICO
    badge: STRATEGIA & INCENTIVI
    image_prompt: Modern Italian industrial rooftop photovoltaic and heat pump system
    link_commento: https://www.gse.it
    ---
    Testo del post...
    """
    with open(filepath, "r", encoding="utf-8") as f:
        contenuto_grezzo = f.read().strip()

    metadati = {
        "titolo_card": "",
        "badge": "ENERTEKNO • FOCUS",
        "image_prompt": "Italian industrial energy efficiency solar panels and heat pump installation",
        "link_commento": ""
    }
    corpo_post = contenuto_grezzo

    if contenuto_grezzo.startswith("---"):
        parti = contenuto_grezzo.split("---", 2)
        if len(parti) == 3:
            header_raw = parti[1].strip()
            corpo_post = parti[2].strip()
            for riga in header_raw.splitlines():
                if ":" in riga:
                    k, v = riga.split(":", 1)
                    k = k.strip().lower()
                    if k in metadati:
                        metadati[k] = v.strip()

    # Se titolo_card non è specificato nei metadati, prende la prima riga non vuota del post
    if not metadati["titolo_card"]:
        prima_riga = next((r.strip("*# ") for r in corpo_post.splitlines() if r.strip()), "EFFICIENZA ENERGETICA")
        metadati["titolo_card"] = prima_riga[:90]

    return corpo_post, metadati

def gestisci_post_manuale_odierno():
    """
    Controlla se esiste manual_posts/YYYY-MM-DD.md per la data di oggi.
    Se esiste e non è ancora stato pubblicato oggi, lo pubblica su LinkedIn e Facebook
    e lo sposta in published/YYYY-MM-DD.md.
    """
    oggi_str = datetime.now().strftime("%Y-%m-%d")
    os.makedirs(CARTELLA_POST_MANUALI, exist_ok=True)
    os.makedirs(CARTELLA_POST_PUBBLICATI, exist_ok=True)

    percorso_manuale = os.path.join(CARTELLA_POST_MANUALI, f"{oggi_str}.md")
    if not os.path.exists(percorso_manuale):
        return False

    print(f"\n>>> [POST MANUALE RILEVATO] Trovato {percorso_manuale}")
    testo_post, meta = leggi_e_analizza_post_manuale(percorso_manuale)

    if not testo_post:
        print("    [Post Manuale WARN] File vuoto, ignorato.")
        return False

    print("    -> Generazione grafica dedicata per il post manuale...")
    img_bytes, mime_type = genera_immagine_social(
        meta["image_prompt"],
        meta["titolo_card"],
        meta["badge"]
    )

    pub_li = pubblica_linkedin(
        testo_post,
        meta["link_commento"],
        img_bytes,
        mime_type,
        forza_pubblicazione=True
    )
    pub_fb = pubblica_facebook(
        testo_post,
        meta["link_commento"],
        img_bytes,
        mime_type,
        forza_pubblicazione=True
    )

    if pub_li or pub_fb:
        destinazione = os.path.join(CARTELLA_POST_PUBBLICATI, f"{oggi_str}.md")
        shutil.move(percorso_manuale, destinazione)
        registra_elemento(f"MANUAL_{oggi_str}", tipologia="post_manuale")
        print(f"    ✅ Post manuale pubblicato e archiviato in {destinazione}")
        return True

    print("    [Post Manuale ERRORE] Nessuna pubblicazione riuscita (controlla token LinkedIn/FB).")
    return False

# -------------------------------------------------------------
# TRASMISSIONE TELEGRAM
# -------------------------------------------------------------
def invia_telegram(chat_id, testo, reply_markup=None):
    if not TELEGRAM_BOT_TOKEN:
        return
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
    if not TELEGRAM_BOT_TOKEN:
        return
    token = str(TELEGRAM_BOT_TOKEN).strip()
    last_update_id = int(leggi_stato_bot("last_telegram_update_id", "0"))
    url = f"https://api.telegram.org/bot{token}/getUpdates?offset={last_update_id + 1}&timeout=5"

    try:
        r = requests.get(url, timeout=10)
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
                    'energivor', 'gasivor', 'csea',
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
def scarica_primo_pdf(allegati, max_bytes=4*1024*1024):
    for doc in allegati:
        url_file = doc.get("url", "")
        if url_file.lower().endswith(".pdf") or "pdf" in url_file.lower():
            try:
                r = requests.get(url_file, headers={'User-Agent':
