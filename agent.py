import os
import re
import time
import json
import hashlib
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
# CONFIGURAZIONE CANALI, LINKEDIN E CONTATTI
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
WHATSAPP_NUMERO = "393517591236"

# ID Telegram personale per ricevere gli alert di rinnovo token LinkedIn (opzionale se usi il Secret)
ADMIN_TELEGRAM_ID = os.getenv("ADMIN_TELEGRAM_ID", "")

CANALI = {
    "PMI_ENERTEKNO": "-1004401878723",          # Canale Diretto Enertekno
    "OBIETTIVO_AMBIENTE": "-1004296691972",     # Sportello Obiettivo Ambiente
    "INSTALLATORI": "-1004405148343",           # Installatori Tech (Conto Termico & Agevolazioni)
    "PROFESSIONISTI": "-1004334924733",         # Professionisti & Consulenti
    "ENTI": "-1004352243891"                    # Enti & PA
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
LINKEDIN_ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN")

MODELLI_DISPONIBILI = [
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash"
]

MAX_NOTIFICHE_GIORNALIERE = 2       # Telegram: max 2 al giorno (08:30 e 17:00)
MAX_POST_LINKEDIN_SETTIMANA = 3     # LinkedIn: max 3 post a settimana per massimizzare reach organica
MIN_ORE_TRA_POST_LINKEDIN = 44      # Almeno ~2 giorni di distanza tra un post LinkedIn e il successivo
LINKEDIN_TOKEN_DURATA_GG = 60

# -------------------------------------------------------------
# PRE-FILTRI TEMATICI STRETTI (ENERGIA, MANOVRA, CYBERSECURITY)
# -------------------------------------------------------------
PAROLE_CORE_ENERGIA = [
    "efficienza energetica", "transizione energetica", "bess",
    "fotovolt", "pompa di calore", "pompe di calore", "conto termico",
    "processi produttivi", "processo produttivo", "diagnosi energetica",
    "accumulo", "batterie", "storage", "transizione 5.0", "cer",
    "comunità energet", "cogeneraz", "recupero termico", "inverter",
    "bems", "auditing energetico", "uni cei en 16247", "ecobonus",
    "detrazioni fiscali", "detrazione", "rinnovabil", "audit102",
    "energivor", "gasivor", "iso 50001"
]

PAROLE_CORE_CYBERSECURITY = [
    "cybersecurity", "cyber security", "sicurezza informatica", "nis2",
    "nis 2", "cybersicurezza", "acn", "agenzia per la cybersicurezza",
    "ransomware", "data breach", "iso 27001", "iso/iec 27001",
    "resilienza operativa", "dora", "sicurezza delle reti",
    "protezione dei dati aziendali", "audit informatico", "vulnerability"
]

PAROLE_CONTESTO_NORMATIVO = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "legge di bilancio", "manovra", "voucher", "cciaa", "camera di commercio",
    "circolare", "regole operative", "portaltermico", "gse", "enea",
    "arera", "norma cei", "norma uni", "delibera", "dgr", "scadenza",
    "fondi", "piattaforma", "mase", "mimit", "impianti", "linee guida",
    "istruzioni operative", "obbligo", "adeguamento", "sanzion"
]

PAROLE_ESCLUSIONE = [
    "infrastruttur", "autostrad", "ferrovi", "stradal", "ponte", "viadotto",
    "porto", "aeroporto", "trasporto pubblico", "metropolitana", "ciclovia",
    "fogna", "fognatur", "acquedotto", "dissesto idrogeologico", "lavori stradali",
    "asfaltatura", "rotatoria", "galleria", "viabilità", "edilizia scolastica",
    "marchi+", "disegni+", "brevetti+", "startup innovativa",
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

def post_linkedin_ultimi_7_giorni():
    conn = sqlite3.connect("storico.db")
    c = conn.cursor()
    sette_giorni_fa = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    c.execute("""
        SELECT COUNT(*) FROM elementi_notificati 
        WHERE data_inserimento >= ? 
          AND tipologia = 'post_linkedin'
    """, (sette_giorni_fa,))
    conteggio = c.fetchone()[0]
    conn.close()
    return conteggio

def puo_pubblicare_su_linkedin():
    """Verifica il limite settimanale (max 3/settimana) e la distanza minima (44 ore)."""
    if not LINKEDIN_ACCESS_TOKEN:
        return False, "Token LinkedIn non configurato"

    post_7gg = post_linkedin_ultimi_7_giorni()
    if post_7gg >= MAX_POST_LINKEDIN_SETTIMANA:
        return False, f"Limite settimanale raggiunto ({post_7gg}/{MAX_POST_LINKEDIN_SETTIMANA} post negli ultimi 7 giorni)"

    ultimo_ts_str = leggi_stato_bot("linkedin_ultimo_post_ts", "")
    if ultimo_ts_str:
        try:
            ultimo_dt = datetime.strptime(ultimo_ts_str, "%Y-%m-%d %H:%M:%S")
            ore_trascorse = (datetime.now() - ultimo_dt).total_seconds() / 3600.0
            if ore_trascorse < MIN_ORE_TRA_POST_LINKEDIN:
                ore_mancanti = round(MIN_ORE_TRA_POST_LINKEDIN - ore_trascorse, 1)
                return False, f"Pausa algoritmica attiva (mancano {ore_mancanti}h al prossimo slot LinkedIn)"
        except Exception:
            pass

    return True, "OK"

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

def leggi_stato_bot(chiave, default=""):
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
# MONITORAGGIO SCADENZA TOKEN LINKEDIN (60 GIORNI) + ALERT TELEGRAM
# -------------------------------------------------------------
def invia_alert_rinnovo_linkedin(motivo_alert, urgente=False):
    destinatario = ADMIN_TELEGRAM_ID.strip() or leggi_stato_bot("admin_chat_id_rilevato", "")
    if not destinatario:
        print(f"    ⚠️ [ALERT LINKEDIN] {motivo_alert} (Imposta ADMIN_TELEGRAM_ID per riceverlo su Telegram)")
        return

    oggi_str = datetime.now().strftime("%Y-%m-%d")
    chiave_alert = f"alert_linkedin_{oggi_str}_{'urgente' if urgente else 'avviso'}"
    if elemento_gia_notificato(chiave_alert):
        return

    prefisso = "🚨 *AZIONE URGENTE RICHIESTA*" if urgente else "⏰ *PROMEMORIA MANUTENZIONE BOT*"
    msg = (
        f"{prefisso}\n\n"
        f"🔑 *Rinnovo Token LinkedIn API*\n"
        f"{motivo_alert}\n\n"
        f"📋 *Come rinnovarlo in 60 secondi:*\n"
        f"1. Apri il generatore OAuth LinkedIn dal pulsante qui sotto.\n"
        f"2. Seleziona l'app, spunta `openid`, `profile`, `w_member_social` e clicca *Request access token*.\n"
        f"3. Copia il nuovo token e aggiornalo su GitHub in:\n"
        f"`Settings -> Secrets and variables -> Actions -> LINKEDIN_ACCESS_TOKEN`."
    )
    tastiera = {
        "inline_keyboard": [
            [{"text": "🔑 Genera Nuovo Token LinkedIn", "url": "https://www.linkedin.com/developers/tools/oauth/token-generator"}],
            [{"text": "⚙️ Apri Secrets GitHub", "url": "https://github.com/enertekno/green-advisor/settings/secrets/actions"}]
        ]
    }
    invia_telegram(destinatario, msg, reply_markup=tastiera)
    registra_elemento(chiave_alert, tipologia='alert_sistema')

def verifica_scadenza_token_linkedin():
    if not LINKEDIN_ACCESS_TOKEN:
        return

    token = str(LINKEDIN_ACCESS_TOKEN).strip()
    impronta_attuale = hashlib.sha256(token.encode()).hexdigest()[:16]
    impronta_salvata = leggi_stato_bot("linkedin_token_hash", "")
    data_attivazione_str = leggi_stato_bot("linkedin_token_data", "")

    oggi = datetime.now()

    if impronta_attuale != impronta_salvata or not data_attivazione_str:
        scrivi_stato_bot("linkedin_token_hash", impronta_attuale)
        scrivi_stato_bot("linkedin_token_data", oggi.strftime("%Y-%m-%d"))
        print("  [LinkedIn Monitor] Nuovo token rilevato: timer scadenza 60 giorni avviato da oggi.")
        return

    try:
        data_attivazione = datetime.strptime(data_attivazione_str, "%Y-%m-%d")
        giorni_trascorsi = (oggi - data_attivazione).days
        giorni_rimanenti = LINKEDIN_TOKEN_DURATA_GG - giorni_trascorsi
        print(f"  [LinkedIn Monitor] Stato token: {giorni_trascorsi}/{LINKEDIN_TOKEN_DURATA_GG} giorni trascorsi (rimangono {giorni_rimanenti} gg).")

        if giorni_rimanenti <= 0:
            invia_alert_rinnovo_linkedin(
                "Il tuo token LinkedIn ha raggiunto i *60 giorni* ed è scaduto. I post automatici sul tuo profilo sono fermi finché non lo aggiorni.",
                urgente=True
            )
        elif giorni_rimanenti in (7, 5, 2, 1):
            invia_alert_rinnovo_linkedin(
                f"Il tuo token LinkedIn scadrà tra *{giorni_rimanenti} giorni* (attivato il {data_attivazione_str}). Rinnovalo ora per non interrompere la pubblicazione automatica.",
                urgente=(giorni_rimanenti <= 2)
            )
    except Exception:
        pass

# -------------------------------------------------------------
# PUBBLICAZIONE LINKEDIN: POST SENZA LINK + PRIMO COMMENTO CON FONTI
# -------------------------------------------------------------
def escape_little_text_linkedin(testo):
    """Escapa i caratteri riservati dal formato Little Text di LinkedIn Posts API."""
    testo = testo.replace("**", "").replace("*", "")
    caratteri_riservati = r'([\\|{}\[\]()<>#~_])'
    return re.sub(caratteri_riservati, r'\\\1', testo)

def rimuovi_url_dal_testo(testo):
    """Rimuove qualsiasi URL dal corpo principale del post per massimizzare la reach organica."""
    senza_url = re.sub(r'https?://\S+|www\.\S+', '', testo)
    senza_url = re.sub(r'\n{3,}', '\n\n', senza_url)
    return senza_url.strip()

def pubblica_primo_commento_linkedin(post_urn, author_urn, testo_commento, headers_base):
    """Pubblica il primo commento sotto il post appena creato con fonte ufficiale e contatto diretto."""
    if not post_urn or not testo_commento:
        return

    urn_encoded = quote(post_urn, safe='')
    url_commenti = f"https://api.linkedin.com/rest/socialActions/{urn_encoded}/comments"

    headers_comm = dict(headers_base)
    headers_comm["Linkedin-Version"] = "202611"

    payload_commento = {
        "actor": author_urn,
        "object": post_urn,
        "message": {
            "text": testo_commento[:1200]
        }
    }

    try:
        r_comm = requests.post(url_commenti, headers=headers_comm, json=payload_commento, timeout=15)
        if r_comm.status_code in (200, 201):
            print("    ✅ [LinkedIn Commento OK] Fonte ufficiale e contatto WhatsApp inseriti nel primo commento.")
        else:
            print(f"    ⚠️ [LinkedIn Commento Avviso {r_comm.status_code}]: {r_comm.text[:180]}")
    except Exception as e:
        print(f"    ⚠️ [LinkedIn Commento Eccezione]: {e}")

def pubblica_su_linkedin(testo_post, titolo_box="", url_fonte=""):
    consentito, motivo = puo_pubblicare_su_linkedin()
    if not consentito:
        print(f"    [LinkedIn Saltato] {motivo}")
        return False

    token = str(LINKEDIN_ACCESS_TOKEN).strip()
    headers_base = {
        "Authorization": f"Bearer {token}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json"
    }

    try:
        r_me = requests.get("https://api.linkedin.com/v2/userinfo", headers=headers_base, timeout=10)
        if r_me.status_code != 200:
            print(f"    ⚠️ [LinkedIn Auth Errore {r_me.status_code}]: {r_me.text[:160]}")
            if r_me.status_code in (401, 403) or "REVOKED" in r_me.text.upper() or "EXPIRED" in r_me.text.upper():
                invia_alert_rinnovo_linkedin(
                    f"LinkedIn ha rifiutato il token di accesso (Errore {r_me.status_code}: token scaduto o revocato).",
                    urgente=True
                )
            return False

        person_id = r_me.json().get("sub")
        if not person_id:
            print("    ⚠️ [LinkedIn] Impossibile recuperare person_id dal profilo.")
            return False

        author_urn = f"urn:li:person:{person_id}"

        # 1. Prepara il post PULITO senza alcun link esterno nel testo
        testo_senza_link = rimuovi_url_dal_testo(testo_post)
        testo_formattato = escape_little_text_linkedin(testo_senza_link)

        headers_post = dict(headers_base)
        headers_post["Linkedin-Version"] = "202611"

        payload = {
            "author": author_urn,
            "commentary": testo_formattato[:2900],
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": []
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False
        }

        r_post = requests.post("https://api.linkedin.com/rest/posts", headers=headers_post, json=payload, timeout=15)
        if r_post.status_code in (200, 201):
            post_urn = r_post.headers.get("x-restli-id", "")
            print(f"    ✅ [LinkedIn OK] Post pubblicato sul profilo personale (ID: {post_urn or 'OK'})")

            # 2. Inserisce subito il primo commento con il link ufficiale e il contatto diretto Desk Enertekno
            testo_wa = quote(f"Salve Enertekno, ho letto il post su LinkedIn riguardo: {titolo_box}")
            link_wa = f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"

            righe_commento = ["📌 Riferimenti operativi e approfondimenti:"]
            if url_fonte and url_fonte.startswith("http"):
                righe_commento.append(f"🔗 Documento / Fonte ufficiale: {url_fonte}")
            righe_commento.append(f"💬 Vuoi una verifica rapida sulla tua azienda? Scrivici direttamente sul Desk Tecnico Enertekno: {link_wa}")

            time.sleep(3)
            pubblica_primo_commento_linkedin(post_urn, author_urn, "\n".join(righe_commento), headers_base)

            # Registra pubblicazione LinkedIn per rispettare il ritmo settimanale
            scrivi_stato_bot("linkedin_ultimo_post_ts", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            registra_elemento(f"linkedin_{url_fonte or datetime.now().timestamp()}", tipologia='post_linkedin')
            return True
        else:
            print(f"    ❌ [LinkedIn Errore {r_post.status_code}]: {r_post.text[:220]}")
            if r_post.status_code in (401, 403):
                invia_alert_rinnovo_linkedin(
                    f"Errore di autorizzazione durante la pubblicazione su LinkedIn ({r_post.status_code}). Verifica o rinnova il token.",
                    urgente=True
                )
            return False

    except Exception as e:
        print(f"    ❌ [LinkedIn Eccezione]: {e}")
        return False

# -------------------------------------------------------------
# TRASMISSIONE TELEGRAM CON VALIDAZIONE LINK E DIAGNOSTICA
# -------------------------------------------------------------
def invia_telegram(chat_id, testo, reply_markup=None):
    token = str(TELEGRAM_BOT_TOKEN).strip()
    url_api = f"https://api.telegram.org/bot{token}/sendMessage"

    tastiera_valida = None
    if reply_markup and "inline_keyboard" in reply_markup:
        righe_valide = []
        for riga in reply_markup["inline_keyboard"]:
            pulsanti_validi = [
                btn for btn in riga
                if btn.get("url", "").startswith(("http://", "https://"))
            ]
            if pulsanti_validi:
                righe_valide.append(pulsanti_validi)
        if righe_valide:
            tastiera_valida = {"inline_keyboard": righe_valide}

    payload = {
        "chat_id": chat_id,
        "text": testo,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    if tastiera_valida:
        payload["reply_markup"] = tastiera_valida

    try:
        r = requests.post(url_api, json=payload, timeout=15)
        if r.status_code != 200:
            payload.pop("parse_mode", None)
            r2 = requests.post(url_api, json=payload, timeout=15)
            if r2.status_code == 200:
                print(f"    [Telegram OK - Testo semplice] Recapitato su {chat_id}")
            else:
                print(f"    ❌ [Telegram ERRORE {r2.status_code}] su {chat_id}: {r2.text}")
        else:
            print(f"    [Telegram OK] Recapitato su {chat_id}")
    except Exception as e:
        print(f"    [Telegram ERRORE CONNESSIONE] {e}")

# -------------------------------------------------------------
# BOT BIDIREZIONALE: COMANDI INTERATTIVI
# -------------------------------------------------------------
def elabora_comandi_telegram_in_arrivo():
    token = str(TELEGRAM_BOT_TOKEN).strip()
    last_update_id = int(leggi_stato_bot("last_telegram_update_id", "0") or "0")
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
            chat_type = msg.get("chat", {}).get("type", "")
            if not testo or not chat_id:
                continue

            if chat_type == "private":
                scrivi_stato_bot("admin_chat_id_rilevato", str(chat_id))

            if testo.startswith("/start") or testo.startswith("/help"):
                guida = (
                    "⚡ *DESK ENERGETICO ENERTEKNO & OBIETTIVO AMBIENTE*\n\n"
                    "Comandi disponibili:\n"
                    "🔍 `/cerca <parola>` : cerca bandi e misure archiviate (es. `/cerca bess`, `/cerca nis2`)\n"
                    "🔧 `/contotermico` : checklist procedure e adempimenti Conto Termico 3.0 per installatori\n"
                    "🔑 `/statolinkedin` : verifica stato token e post pubblicati su LinkedIn\n"
                    "📞 `/contatti` : recapiti diretti per consulenza su pratiche GSE/ENEA e diagnosi"
                )
                invia_telegram(chat_id, guida)

            elif testo.startswith("/statolinkedin"):
                data_att = leggi_stato_bot("linkedin_token_data", "")
                post_7gg = post_linkedin_ultimi_7_giorni()
                if not LINKEDIN_ACCESS_TOKEN or not data_att:
                    invia_telegram(chat_id, "⚠️ Nessun token LinkedIn attivo configurato.")
                else:
                    gg = (datetime.now() - datetime.strptime(data_att, "%Y-%m-%d")).days
                    rim = max(0, LINKEDIN_TOKEN_DURATA_GG - gg)
                    invia_telegram(
                        chat_id,
                        f"🔑 *Stato LinkedIn Lead Engine:*\n"
                        f"• Token attivato il: `{data_att}` (rimangono *{rim} giorni*)\n"
                        f"• Post pubblicati ultimi 7 giorni: *{post_7gg}/{MAX_POST_LINKEDIN_SETTIMANA}*"
                    )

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
# PRE-FILTRO LOCALE STRETTO (ENERGIA, MANOVRA, CYBERSECURITY)
# -------------------------------------------------------------
def ha_attinenza_stretta(titolo, testo):
    contenuto = (titolo + " " + testo).lower()

    if any(esclusa in contenuto for esclusa in PAROLE_ESCLUSIONE):
        return False

    ha_energia = any(core in contenuto for core in PAROLE_CORE_ENERGIA)
    ha_cyber = any(cyb in contenuto for cyb in PAROLE_CORE_CYBERSECURITY)

    if not (ha_energia or ha_cyber):
        return False

    ha_contesto = any(ctx in contenuto for ctx in PAROLE_CONTESTO_NORMATIVO)
    return ha_contesto

# -------------------------------------------------------------
# RACCOLTA FONTI MAPPATE (ENERGIA, DECRETI MASE, ENEA, ACN CYBER)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Avvisi"},
        {"url": "https://www.mase.gov.it/decreti", "fonte": "MASE - Decreti Ministeriali & Direttoriali"},
        {"url": "https://www.mase.gov.it/comunicati", "fonte": "MASE - Sala Stampa"},
        {"url": "https://www.efficienzaenergetica.enea.it/per-le-imprese/diagnosi-energetiche.html", "fonte": "ENEA - Diagnosi Energetiche & Audit102"},
        {"url": "https://www.efficienzaenergetica.enea.it/detrazioni-fiscali.html", "fonte": "ENEA - Detrazioni & Ecobonus"},
        {"url": "https://www.gse.it/servizi-per-te/efficienza-energetica/conto-termico", "fonte": "GSE - Conto Termico"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Regole Operative"},
        {"url": "https://www.mimit.gov.it/it/notizie-stampa", "fonte": "MIMIT - Incentivi, Transizione & Digitale"},
        {"url": "https://www.arera.it/atti-e-provvedimenti/delibere", "fonte": "ARERA - Normativa Tecnica & Reti"},
        {"url": "https://www.acn.gov.it/portale/notizie", "fonte": "ACN - Cybersicurezza & NIS2"},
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

                if len(testo) > 8 and any(k in stringa_controllo for k in [
                    'efficienza energetica', 'transizione energetica', 'bess',
                    'fotovolt', 'pompa di calore', 'pompe di calore', 'conto termico',
                    'accumulo', 'batterie', 'transizione 5.0', 'cer', 'diagnosi energetica',
                    'diagnosi', 'audit102', 'energivor', 'gasivor', 'linee guida',
                    'decreto direttoriale', 'decreto ministeriale', 'legge di bilancio',
                    'manovra', 'bando', 'contribut', 'voucher', 'incentiv', 'dd_dee',
                    'cybersecurity', 'cybersicurezza', 'nis2', 'sicurezza informatica', 'iso 27001'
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
                    if trovati >= 20:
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
            for voce in dati.entries[:8]:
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
# DOWNLOAD PDF ED ESTRAZIONE PAGINA (SUPPORTA LINK DIRETTI A PDF)
# -------------------------------------------------------------
def scarica_primo_pdf(allegati, max_bytes=4*1024*1024):
    for doc in allegati:
        url_file = doc.get("url", "")
        if url_file.lower().endswith(".pdf") or "pdf" in url_file.lower():
            try:
                r = requests.get(url_file, headers={'User-Agent': 'Mozilla/5.0'}, stream=True, timeout=12)
                if r.status_code == 200:
                    contenuto = bytearray()
                    for chunk in r.iter_content(chunk_size=65536):
                        contenuto.extend(chunk)
                        if len(contenuto) > max_bytes:
                            break
                    return bytes(contenuto), doc.get("nome", "Documento_Ufficiale.pdf")
            except Exception:
                return None, None
    return None, None

def analizza_pagina(url):
    if url.lower().endswith(".pdf"):
        return "DOCUMENTO PDF DIRETTO SCARICATO DALLA FONTE UFFICIALE", [{"nome": "Testo Integrale Decreto (PDF)", "url": url}]

    try:
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}, timeout=10)
        if "application/pdf" in r.headers.get("Content-Type", "").lower():
            return "DOCUMENTO PDF DIRETTO SCARICATO DALLA FONTE UFFICIALE", [{"nome": "Testo Integrale Decreto (PDF)", "url": url}]

        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for a in soup.find_all('a', href=True):
            href = a['href']
            label = a.get_text(strip=True)
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'guida', 'faq', 'disciplinare', 'istruzion']):
                if href.startswith('/'):
                    href = urljoin(url, href)
                if href.startswith(('http://', 'https://')):
                    allegati.append({"nome": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo = " ".join(soup.stripped_strings)
        return testo[:12000], allegati[:3]
    except Exception:
        return "", []

# -------------------------------------------------------------
# PULIZIA JSON E VALUTAZIONE AI (TELEGRAM + LINKEDIN LEAD ENGINE)
# -------------------------------------------------------------
def pulisci_e_carica_json(testo_grezzo):
    testo_pulito = testo_grezzo.strip()
    testo_pulito = re.sub(r'^```json\s*', '', testo_pulito, flags=re.IGNORECASE)
    testo_pulito = re.sub(r'^```\s*', '', testo_pulito)
    testo_pulito = re.sub(r'\s*```$', '', testo_pulito)
    return json.loads(testo_pulito.strip())

def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    pdf_bytes, nome_pdf = scarica_primo_pdf(allegati)

    prompt = f"""
    Sei il Direttore Tecnico e Commerciale di Enertekno e Obiettivo Ambiente.
    Devi filtrare le notizie e tradurre quelle rilevanti in schede chiare per Telegram e in un post ad alta conversione per il tuo profilo personale LinkedIn rivolto a decisori aziendali (imprenditori, CFO, energy manager, IT manager).
    RISPONDI ESCLUSIVAMENTE CON UN OGGETTO JSON VALIDO, senza testo introduttivo né commenti.

    Fonte: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    CRITERI DI AMMISSIONE (SE NON RIENTRA QUI, RISPONDI {{"pertinente": false}}):
    1. TEMI AMMESSI:
       - Efficienza energetica (efficienza nei processi produttivi, diagnosi energetiche D.Lgs. 102/14, Portale Audit102 ENEA, energivori e gasivori).
       - Transizione energetica (Transizione 5.0, CER).
       - BESS (sistemi di accumulo elettrochimico / batterie).
       - Fotovoltaico e Pompe di calore.
       - Conto Termico (2.0 / 3.0) e relative procedure/adempimenti GSE.
       - Bandi, incentivi e normative tecniche di riferimento (CEI, UNI, GSE, ENEA, ARERA).
       - Legge di Bilancio / Manovra: aiuti/detrazioni/incentivi alle imprese e famiglie su efficienza energetica, transizione energetica, pompe di calore, fotovoltaico, BESS.
       - Cybersecurity & Sicurezza Informatica aziendale (Direttiva NIS2, adempimenti ACN, certificazioni ISO 27001, bandi/voucher per sicurezza informatica e digitalizzazione sicura PMI).
    2. ESCLUSIONE ASSOLUTA (pertinente: false):
       - Infrastrutture pubbliche (strade, ponti, ferrovie, porti, aeroporti, dighe, acquedotti, trasporto pubblico, lavori stradali).
       - Cronaca o geopolitica priva di impatti su impianti, norme tecniche, cybersecurity aziendale o agevolazioni.

    REGOLE PER "POST_LINKEDIN" (METODO ACQUISIZIONE CLIENTI B2B A COSTO ZERO):
    Scrivi un post in prima persona (140-220 parole) pensato per generare commenti e richieste in DM da potenziali clienti Enertekno:
    1. PRIME 2 RIGHE (HOOK ENTRO 210 CARATTERI): Non iniziare con "È stato pubblicato il decreto...". Apri con una soglia economica, una scadenza perentoria o l'errore concreto che fa perdere soldi o sanzionare un'azienda (es. "Molte PMI stanno pianificando il fotovoltaico con accumulo senza sapere che un dettaglio burocratico blocca l'incentivo.").
    2. CORPO AD ALTO VALORE (3 punti elenco con 🔹):
       🔹 Impatto economico reale: quanto si recupera in euro/% o quale sanzione/costo si evita.
       🔹 Il vincolo critico dove si sbaglia: il requisito tecnico/documentale da verificare prima di firmare preventivi o avviare lavori (es. diagnosi ante-operam, portale GSE/ENEA/ACN, cumulabilità).
       🔹 Passo pratico immediato per l'azienda.
    3. CHIUSURA CONVERSAZIONALE (NO VENDITA DIRETTA):
       - NON inserire nessun URL o link nel testo (verranno messi automaticamente nel primo commento).
       - NON usare frasi pubblicitarie tipo "Contattaci per un preventivo".
       - Chiudi con una domanda aperta rivolta a imprenditori/manager + un invito a commentare una parola chiave (es. "Commenta DIAGNOSI / CONTO TERMICO / NIS2 qui sotto o scrivimi in privato se vuoi verificare la situazione della tua azienda").
       - Usa 3-4 hashtag mirati alla fine (#EfficienzaEnergetica #TransizioneEnergetica #BandiImprese #Cybersecurity #Enertekno).
       - MAI usare asterischi Markdown (* o **).
    - Se la notizia riguarda SOLO privati/condomini senza impatto B2B, lascia "POST_LINKEDIN" vuoto ("").

    Smistamento target Telegram:
    - Se bando/incentivo solo per PRIVATI o FAMIGLIE (no imprese): compila SOLO "INSTALLATORI" e "PROFESSIONISTI".
    - Se riguarda CYBERSECURITY / NIS2 per aziende: compila "PMI" e "PROFESSIONISTI".
    - Se per IMPRESE / PROCESSI PRODUTTIVI / DIAGNOSI ENERGETICHE / MANOVRA / CONTO TERMICO: compila "PMI", "INSTALLATORI", "PROFESSIONISTI".
    - Se specificatamente per PA (escluso infrastrutture pubbliche): compila "ENTI".

    Struttura JSON richiesta:
    {{
      "pertinente": true,
      "categoria": "ANTICIPAZIONE_MANOVRA" oppure "INCENTIVO_IMPRESE" oppure "INCENTIVO_PRIVATI_FAMIGLIE" oppure "PROCEDURA_CONTO_TERMICO_NORMATIVA" oppure "CYBERSECURITY_IMPRESE",
      "titolo_efficace": "TITOLO BREVE IN MAIUSCOLO CON TEMA E VANTAGGIO",
      "POST_LINKEDIN": "Testo completo del post LinkedIn senza URL e senza asterischi Markdown (oppure stringa vuota se solo per privati)",
      "schede": {{
        "PMI": {{
          "sintesi_vantaggio": "Cosa prevede l'incentivo, il bando, l'obbligo (energia o cybersecurity) o la norma in modo chiaro",
          "esempio_rientro": "Impatto economico stimato, contributo ottenibile o rischio evitato",
          "chi_accede_in_chiaro": "Chi può accedere o chi è obbligato (PMI, energivori, soggetti NIS2, processi produttivi, ecc.)",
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
          "quadro_normativo": "Riferimento normativo tecnico (Decreto, Regole GSE, Delibera ARERA, Direttiva NIS2, Norma CEI/UNI/ISO)",
          "perizie_asseverazioni": "Requisiti di diagnosi energetica, APE, audit o asseverazioni",
          "cumulo_incentivi": "Regole di cumulabilità o obblighi",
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

    client = genai.Client(
        api_key=GEMINI_API_KEY,
        http_options={'api_version': 'v1beta'}
    )

    parti_contenuto = []
    if pdf_bytes:
        parti_contenuto.append(types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"))
        prompt += f"\n[Nota: analizza con priorità i requisiti tecnici del PDF '{nome_pdf}']"
    parti_contenuto.append(prompt)

    for mod in MODELLI_DISPONIBILI:
        try:
            print(f"    [AI] Valutazione con {mod} (v1beta)...")
            response = client.models.generate_content(
                model=mod,
                contents=parti_contenuto,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            dati = pulisci_e_carica_json(response.text)
            dati["_errore_tecnico"] = False
            time.sleep(10)
            return dati
        except Exception as e:
            err = str(e)
            print(f"    ⚠️ [ERRORE API su {mod}]: {err[:180]}")
            if "429" in err or "quota" in err.lower():
                time.sleep(30)
            continue

    return {"pertinente": False, "_errore_tecnico": True}

# -------------------------------------------------------------
# DISPATCH CANALI TELEGRAM (INVARIATO) + LINKEDIN LEAD ENGINE
# -------------------------------------------------------------
def inoltra_a_canali(dati, url_fonte, fonte_originale):
    schede = dati.get("schede", {})
    categoria = dati.get("categoria", "INCENTIVO_IMPRESE")
    titolo_box = dati.get("titolo_efficace", "AGGIORNAMENTO EFFICIENZA ENERGETICA").upper()
    allegati = [d for d in dati.get("documenti_utili", []) if d.get("url", "").startswith(("http://", "https://"))]
    post_linkedin = dati.get("POST_LINKEDIN", "").strip()

    allegati_str = ""
    if allegati:
        allegati_str = "\n📄 *Documenti ufficiali:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica file')}]({doc.get('url')})\n" for doc in allegati
        )

    avviso_bozza = ""
    if categoria == "ANTICIPAZIONE_MANOVRA":
        avviso_bozza = (
            "⚠️ *NOTA: PROPOSTA LEGGE DI BILANCIO (NON ANCORA DEFINITIVA)*\n"
            "_Misura inserita nella manovra in discussione: attendere l'approvazione definitiva prima di avviare i lavori._\n\n"
        )

    # 0. PUBBLICAZIONE SU LINKEDIN (POST SENZA LINK + PRIMO COMMENTO CON FONTE E CONTATTO)
    if post_linkedin and "PMI" in schede:
        if categoria == "ANTICIPAZIONE_MANOVRA":
            post_linkedin = (
                "⚠️ AGGIORNAMENTO MANOVRA (MISURA IN DISCUSSIONE - NON ANCORA DEFINITIVA)\n\n"
                + post_linkedin
            )
        pubblica_su_linkedin(post_linkedin, titolo_box=titolo_box, url_fonte=url_fonte)

    # 1A. CANALE DIRETTO ENERTEKNO - PMI & PROCESSI PRODUTTIVI
    if "PMI" in schede and CANALI.get("PMI_ENERTEKNO"):
        s = schede["PMI"]
        hashtag_ek = "#Enertekno #Cybersecurity #NIS2 #BandiImprese" if categoria == "CYBERSECURITY_IMPRESE" else "#Enertekno #EfficienzaEnergetica #Fotovoltaico #BESS"
        msg_ek = (
            f"⚡ *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"💰 *Cosa prevede:*\n"
            f"{s.get('sintesi_vantaggio')}\n\n"
            f"📈 *Impatto economico & Vantaggi:*\n"
            f"{s.get('esempio_rientro')}\n\n"
            f"🏭 *Chi riguarda:*\n"
            f"{s.get('chi_accede_in_chiaro')}\n\n"
            f"⏱ *Modalità & Scadenza:*\n"
            f"{s.get('come_funziona_sportello')}\n\n"
            f"🎯 *Cosa fare subito:*\n"
            f"{s.get('cosa_fare_ora')}\n"
            f"{allegati_str}\n"
            f"{hashtag_ek}"
        )
        testo_wa_ek = quote(f"Salve Enertekno, vorrei una verifica per: {titolo_box}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Valutazione al Desk Tecnico", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa_ek}"}],
                [{"text": "🌐 Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_ek, reply_markup=tastiera_ek)
        salva_scheda_archivio(url_fonte + "_PMI", titolo_box, "PMI", msg_ek)

    # 1B. CANALE OBIETTIVO AMBIENTE (solo temi energetici/ambientali)
    if "PMI" in schede and categoria != "CYBERSECURITY_IMPRESE" and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        msg_oa = (
            f"🏢 *OBIETTIVO AMBIENTE | SPORTELLO ENERGIA*\n\n"
            f"⚡ *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"💶 *Agevolazione / Novità:*\n"
            f"{s.get('sintesi_vantaggio')}\n\n"
            f"🏭 *Destinatari:*\n"
            f"{s.get('chi_accede_in_chiaro')}\n\n"
            f"📈 *Valutazione economica:*\n"
            f"{s.get('esempio_rientro')}\n\n"
            f"⏱ *Tempistiche:*\n"
            f"{s.get('come_funziona_sportello')}\n\n"
            f"⚖️ *Indicazione operativa:*\n"
            f"{s.get('cosa_fare_ora')}\n"
            f"{allegati_str}\n"
            f"#ObiettivoAmbiente #TransizioneEnergetica #Efficienza"
        )
        testo_wa_oa = quote(f"Salve Obiettivo Ambiente, vorrei supporto tecnico per: {titolo_box}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Chiedi al Desk Energia", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa_oa}"}],
                [{"text": "🌐 Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    # 2. CANALE INSTALLATORI (FOCUS CONTO TERMICO, PROCEDURE & CONSULENZA)
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        msg_inst = (
            f"🔧 *FOCUS INSTALLATORI | PROCEDURE & AGEVOLAZIONI*\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"⚙️ *Impianti & Opportunità:*\n"
            f"{s.get('opportunita_cantieri')}\n\n"
            f"📋 *Procedure e Adempimenti (Conto Termico / GSE / ENEA):*\n"
            f"{s.get('procedure_adempimenti_ct')}\n\n"
            f"💼 *Supporto Pratiche & Consulenza Enertekno:*\n"
            f"{s.get('leva_consulenza')}\n\n"
            f"⏳ *Scadenze:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#ContoTermico #Installatori #PompeDiCalore #Fotovoltaico #BESS"
        )
        testo_wa_inst = quote(f"Salve Enertekno, vorrei una consulenza sulle pratiche/adempimenti per: {titolo_box}")
        tastiera_inst = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Consulenza Pratica GSE/ENEA", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa_inst}"}],
                [{"text": "🌐 Regole & Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["INSTALLATORI"], msg_inst, reply_markup=tastiera_inst)
        salva_scheda_archivio(url_fonte + "_INST", titolo_box, "INSTALLATORI", msg_inst)

    # 3. CANALE PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg_prof = (
            f"📐 *NORMATIVA TECNICA & ASSEVERAZIONI*\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"⚖️ *Riferimento tecnico/normativo:*\n"
            f"{s.get('quadro_normativo')}\n\n"
            f"📑 *Diagnosi, Audit & Asseverazioni:*\n"
            f"{s.get('perizie_asseverazioni')}\n\n"
            f"🔄 *Cumulabilità / Obblighi:* {s.get('cumulo_incentivi')}\n"
            f"⏳ *Scadenze:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#NormativaTecnica #DiagnosiEnergetica #Asseverazioni"
        )
        testo_wa_prof = quote(f"Salve Enertekno, vorrei confrontarmi sugli adempimenti tecnici per: {titolo_box}")
        tastiera_prof = {
            "inline_keyboard": [
                [{"text": "💬 Collabora con il Desk Tecnico", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa_prof}"}],
                [{"text": "🌐 Testo Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PROFESSIONISTI"], msg_prof, reply_markup=tastiera_prof)

    # 4. CANALE ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        msg_enti = (
            f"🏛 *EFFICIENZA ENERGETICA EDIFICI PA*\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"💶 *Misura:*\n"
            f"{s.get('opportunita_pa')}\n\n"
            f"⏱ *Indicazioni RUP:*\n"
            f"{s.get('azione_rup')}\n\n"
            f"⏳ *Scadenza:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#EfficienzaPA #ContoTermicoPA"
        )
        testo_wa_enti = quote(f"Salve Enertekno, chiediamo supporto RUP per: {titolo_box}")
        tastiera_enti = {
            "inline_keyboard": [
                [{"text": "💬 Assistenza RUP WhatsApp", "url": f"[https://wa.me/](https://wa.me/){WHATSAPP_NUMERO}?text={testo_wa_enti}"}],
                [{"text": "🌐 Fonte Istituzionale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["ENTI"], msg_enti, reply_markup=tastiera_enti)

# -------------------------------------------------------------
# AVVIO OPERATIVO CONTROLLATO (08:30 E 17:00)
# -------------------------------------------------------------
def avvia_agente():
    ora_italiana_dt = datetime.utcnow() + timedelta(hours=1)
    ora_attuale = ora_italiana_dt.strftime("%H:%M")
    print(f"=== AVVIO MONITORAGGIO MIRATO ENERTEKNO ({ora_attuale} CET) ===")

    if not GEMINI_API_KEY:
        print("❌ ERRORE: GEMINI_API_KEY assente.")
        return

    init_db()
    elabora_comandi_telegram_in_arrivo()
    verifica_scadenza_token_linkedin()

    # Controllo anti-invio notturno in caso di ritardi dei server GitHub Actions
    if ora_italiana_dt.hour < 8 or ora_italiana_dt.hour >= 19:
        print(f"🛑 Fuori fascia oraria consentita ({ora_attuale} CET). Nessun invio effettuato.")
        return

    inviate_oggi = notifiche_inviate_oggi()
    print(f"Notifiche già inviate oggi: {inviate_oggi}/{MAX_NOTIFICHE_GIORNALIERE}")
    if inviate_oggi >= MAX_NOTIFICHE_GIORNALIERE:
        print(f"🛑 Raggiunto il limite massimo giornaliero di {MAX_NOTIFICHE_GIORNALIERE} notifiche. Nessun altro invio oggi.")
        return

    voci = estrai_novita_fonti()
    print(f"Scansione completata: {len(voci)} elementi candidati.\n")

    conteggio_inviati_sessione = 0
    chiamate_ai_effettuate = 0
    MAX_CHIAMATE_AI = 6
    TARGET_INVII_FASCIA = 1  # Al massimo 1 news per fascia oraria (08:30 / 17:00)

    for idx, voce in enumerate(voci, start=1):
        if conteggio_inviati_sessione >= TARGET_INVII_FASCIA or chiamate_ai_effettuate >= MAX_CHIAMATE_AI:
            break

        id_elemento = voce["id"]
        titolo_sintetico = voce["titolo"][:45].strip()

        if elemento_gia_notificato(id_elemento):
            continue

        testo, allegati = analizza_pagina(voce["link"])
        is_pdf_diretto = (testo == "DOCUMENTO PDF DIRETTO SCARICATO DALLA FONTE UFFICIALE")

        if not is_pdf_diretto and len(testo) < 80:
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        if not is_pdf_diretto and not ha_attinenza_stretta(voce["titolo"], testo):
            print(f"[{idx:02d}/{len(voci)}] [SCARTATO FUORI TARGET] {titolo_sintetico}...")
            registra_elemento(id_elemento, tipologia='scartato')
            continue

        print(f"\n[{idx:02d}/{len(voci)}] >>> [ANALISI AI IN TARGET] {titolo_sintetico}...")
        chiamate_ai_effettuate += 1
        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("_errore_tecnico"):
            print("  -> Errore temporaneo API: lascio la notizia in coda per il prossimo ciclo.")
            continue

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f"  -> Pubblicazione su: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
            conteggio_inviati_sessione += 1
            registra_elemento(id_elemento, tipologia='notizia_o_bando')
        else:
            print("  -> Scartato dall'AI (non strettamente in target).")
            registra_elemento(id_elemento, tipologia='non_pertinente')

    if conteggio_inviati_sessione == 0:
        print("\n✅ Nessuna novità rilevante in questa fascia oraria: nessun messaggio inviato.")
    else:
        print(f"\n✅ Ciclo completato: inviata {conteggio_inviati_sessione} scheda in target (Totale oggi: {inviate_oggi + conteggio_inviati_sessione}/{MAX_NOTIFICHE_GIORNALIERE}).")

if __name__ == "__main__":
    avvia_agente()
