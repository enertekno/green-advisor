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
# 1. CALENDARIO RICORRENZE CELEBRATIVE
# -------------------------------------------------------------
RICORRENZE_ANNUALI = {
    "01-26": {
        "titolo": "GIORNATA INTERNAZIONALE DELL'ENERGIA PULITA",
        "tema": "Transizione verso fonti rinnovabili, indipendenza energetica e riduzione delle emissioni industriali.",
        "priorita_imprese": "Pianificare impianti fotovoltaici in autoconsumo e sistemi di accumulo per stabilizzare i costi.",
        "azione_desk": "Analisi dei consumi orari per dimensionare l'impianto rinnovabile più redditizio."
    },
    "02-16": {
        "titolo": "GIORNATA DEL RISPARMIO ENERGETICO (M'ILLUMINO DI MENO)",
        "tema": "Cultura dell'efficienza immediata ed eliminazione degli assorbimenti passivi.",
        "priorita_imprese": "Monitoraggio carichi con sensori IoT e spegnimento controllato dei cicli ausiliari fuori turno.",
        "azione_desk": "Rilievo strumentale dei consumi fantasma per abbattere la bolletta fino al 15% a costo zero."
    },
    "03-05": {
        "titolo": "GIORNATA MONDIALE DELL'EFFICIENZA ENERGETICA",
        "tema": "Investimenti mirati sui processi produttivi con massimo ritorno economico (ROI).",
        "priorita_imprese": "Sostituzione motori con inverter, recupero termico dai fumi e coibentazione delle linee vapore.",
        "azione_desk": "Diagnosi Energetica UNI CEI EN 16247 con piano di interventi ammortizzabili entro 3 anni."
    },
    "04-22": {
        "titolo": "GIORNATA MONDIALE DELLA TERRA",
        "tema": "Sostenibilità ambientale integrata con le agevolazioni fiscali vigenti.",
        "priorita_imprese": "Migliorare il rating creditizio aziendale grazie alla rendicontazione dei parametri ESG.",
        "azione_desk": "Screening integrato sicurezza-ambiente ed efficienza energetica per valorizzare gli asset dell'impresa."
    },
    "06-05": {
        "titolo": "GIORNATA MONDIALE DELL'AMBIENTE",
        "tema": "Economia circolare e valorizzazione delle superfici aziendali senza consumo di suolo.",
        "priorita_imprese": "Installazione fotovoltaico su capannoni industriali e passaggio a biometano o pompe di calore.",
        "azione_desk": "Studio di fattibilità tecnica per l'autoconsumo totale e la cessione dell'energia in eccesso."
    },
    "10-22": {
        "titolo": "GIORNATA MONDIALE DELL'ENERGIA",
        "tema": "Autoproduzione fotovoltaica, sicurezza delle forniture e taglio dei costi fissi per l'industria.",
        "priorita_imprese": "Ridurre il prelievo da rete nelle fasce F1/F2 con fotovoltaico su tetto e gestione intelligente dei carichi.",
        "azione_desk": "Audit preliminare dei consumi per individuare gli sprechi ed evitare impatti dalla volatilità del PUN."
    },
    "10-24": {
        "titolo": "GIORNATA DI AZIONE PER IL CLIMA",
        "tema": "Tracciamento dell'impronta carbonica (Carbon Footprint) e decarbonizzazione delle filiere.",
        "priorita_imprese": "Conformità ai requisiti ESG e Scope 1-2 richiesti dai committenti e dal settore bancario.",
        "azione_desk": "Valutazione dell'impatto emissivo aziendale e introduzione di tecnologie ad alta efficienza termica."
    }
}

# -------------------------------------------------------------
# 2. SCADENZARIO NORMATIVO & ADEMPIMENTI RICORRENTI (CON PREAVVISO)
# -------------------------------------------------------------
SCADENZE_NORMATIVE_RICORRENTI = {
    "03-31": {
        "titolo": "DICHIARAZIONE ANNUALE CONSUMI ENERGIA ELETTRICA (AGENZIA DOGANE)",
        "chi_riguarda": "Aziende con impianti fotovoltaici > 20 kW in scambio sul posto/cessione parziale e officine elettriche.",
        "cosa_succede": "Scade l'invio telematico della dichiarazione annuale dei consumi e della produzione di energia elettrica.",
        "azione_immediata": "Verificare i registri UTF e trasmettere i dati entro il 31 marzo per evitare sanzioni amministrative.",
        "canali": ["PMI_ENERTEKNO", "INSTALLATORI", "PROFESSIONISTI"]
    },
    "05-31": {
        "titolo": "COMUNICAZIONE FUEL MIX E OBBLIGHI AMBIENTALI IMPIANTI",
        "chi_riguarda": "Produttori di energia, impianti cogenerazione e aziende soggette a rendicontazione ambientale.",
        "cosa_succede": "Chiusura finestra ordinaria per comunicazioni dati produzione e bilanci energetici annuali.",
        "azione_immediata": "Allineare i dati di misura dei contatori di produzione con i portali GSE e Terna.",
        "canali": ["OBIETTIVO_AMBIENTE", "PROFESSIONISTI"]
    },
    "11-16": {
        "titolo": "ISCRIZIONE ELENCHI ENERGIVORI E GASIVORI (PORTALE CSEA)",
        "chi_riguarda": "Imprese manifatturiere con consumi elettrici >= 1 GWh/anno o gas >= 1 GWh/anno.",
        "cosa_succede": "Chiusura della finestra ordinaria CSEA per ottenere gli sgravi sugli oneri di sistema per l'anno successivo.",
        "azione_immediata": "Controllare l'avvenuta validazione della pratica sul portale CSEA e il rispetto delle condizionalità green (Diagnosi Energetica / FER).",
        "canali": ["PMI_ENERTEKNO", "OBIETTIVO_AMBIENTE", "PROFESSIONISTI"]
    },
    "12-05": {
        "titolo": "DIAGNOSI ENERGETICA OBBLIGATORIA (D.LGS. 102/2014 - PORTALE ENEA)",
        "chi_riguarda": "Grandi imprese e imprese energivore soggette ad audit energetico quadriennale.",
        "cosa_succede": "Termine perentorio per il caricamento della Diagnosi Energetica conforme UNI CEI EN 16247 sul portale ENEA.",
        "azione_immediata": "Verificare la presenza dei misuratori dedicati per aree funzionali e completare l'invio tramite EGE certificato.",
        "canali": ["PMI_ENERTEKNO", "OBIETTIVO_AMBIENTE", "PROFESSIONISTI"]
    }
}

# -------------------------------------------------------------
# PRE-FILTRI MULTI-LIVELLO (BANDI, MANOVRA, ADEMPIMENTI, TECNICA)
# -------------------------------------------------------------
PAROLE_FINANZA = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "bilancio", "manovra", "dpb", "voucher", "cciaa", "camera di commercio",
    "interpello", "faq", "circolare", "chiariment", "vademecum", "delibera", "dgr",
    "consiglio dei ministri", "cdm", "disegno di legge", "ddl", "schema di decreto"
]

PAROLE_ENERGIA = [
    "transizione energetica",
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "comunità energet", "cer", "5.0", "decarbonizz", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica",
    "conto termico", "terziario", "climatizzaz", "cogeneraz", "ecobonus", "superbonus",
    "detrazioni", "detrazione", "calore", "enea", "arera", "energivor", "gasivor",
    "fusionsolar", "cop31", "cop30", "terna", "e-distribuzione"
]

PAROLE_DECARBONIZZAZIONE_TREND = [
    "transizione energetica",
    "decarbonizzaz", "carbon footprint", "scope 1", "scope 2", "scope 3",
    "cbam", "ets", "csrd", "esg", "bilancio di sostenibilità", "case green",
    "direttiva epbd", "net zero", "emissioni zero", "tassonomia ue",
    "transizione ecologica", "mix energetico", "prezzo pun", "mercato elettrico",
    "ppa", "agrivoltaico", "idrogeno verde", "biometano industriale"
]

PAROLE_TECNICHE_OPERATIVE = [
    "scadenza", "adempiment", "portale", "migrazion", "cloud", "csea",
    "dogane", "dichiarazione", "obblig", "sanzion", "aggiornamento",
    "piattaforma", "vertice", "conferenza", "connession", "tica", "regole operative"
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
        "titolo": "TRANSIZIONE 5.0 | CREDITO D'IMPOSTA FINO AL 45%",
        "ente": "MIMIT / GSE",
        "sintesi_vantaggio": "Credito d'imposta fino al 45% per impianti fotovoltaici e macchinari che riducono i consumi.",
        "esempio_rientro": "Investimento di 100.000 €: recupero fiscale di 45.000 € compensabile in F24, rientro in 2,4 anni.",
        "chi_accede": "Tutte le imprese con sede in Italia (manifattura, terziario, servizi) con perizia asseverata EGE.",
        "scadenza": "Sportello aperto continuativo fino a esaurimento fondi PNRR.",
        "azione": "Eseguire la diagnosi energetica ex-ante per calcolare il risparmio certificato prima dell'ordine fornitori.",
        "nota_oa": "Il Desk Tecnico Enertekno coordina i rilievi strumentali e la perizia EGE a supporto dei clienti di Obiettivo Ambiente."
    },
    {
        "chiave": "focus_conto_termico_civile",
        "titolo": "CONTO TERMICO | RIMBORSO GSE FINO AL 65% SU C/C",
        "ente": "GSE",
        "sintesi_vantaggio": "Bonifico diretto sul conto corrente aziendale a copertura fino al 65% della spesa per pompe di calore e relamping.",
        "esempio_rientro": "Centrale termica da 50.000 €: rimborso GSE di 32.500 € in un'unica soluzione, rientro in 1,8 anni.",
        "chi_accede": "Alberghi, strutture ricettive, cliniche, centri direzionali e PMI proprietarie o locatarie di immobili.",
        "scadenza": "Misura a sportello continuativo senza scadenza.",
        "azione": "Recuperare le bollette gas dell'ultimo biennio per calcolare l'incentivo esatto spettante prima di sostituire i generatori.",
        "nota_oa": "Supporto completo: dalla diagnosi termica preliminare fino all'accredito sul portale GSE."
    },
    {
        "chiave": "focus_voucher_cciaa_doppia_transizione",
        "titolo": "VOUCHER CAMERALI | FONDO PERDUTO FINO AL 70%",
        "ente": "Camere di Commercio (Unioncamere)",
        "sintesi_vantaggio": "Contributo a fondo perduto da 3.000 € a 10.000 € per finanziare diagnosi energetiche e audit ISO 50001.",
        "esempio_rientro": "Una diagnosi energetica da 6.000 € viene coperta per 4.200 € dalla Camera di Commercio: costo reale residuo 1.800 €.",
        "chi_accede": "Micro, Piccole e Medie Imprese iscritte al Registro Imprese della provincia di competenza.",
        "scadenza": "Bandi a sportello periodico su base provinciale con finestre prefissate.",
        "azione": "Verificare il plafond aperto presso la propria CCIAA e prenotare la domanda di contributo.",
        "nota_oa": "Obiettivo Ambiente predispone il dossier tecnico e la relazione asseverata necessaria per la liquidazione del voucher."
    },
    {
        "chiave": "focus_cer_imprese",
        "titolo": "COMUNITÀ ENERGETICHE (CER) | TARIFFA VENTENNALE GSE",
        "ente": "MASE / GSE",
        "sintesi_vantaggio": "Tariffa incentivante fissa garantita per 20 anni su ogni kWh di energia rinnovabile condiviso.",
        "esempio_rientro": "Per un capannone con 150 kWp, l'autoconsumo unito all'incentivo sull'energia condivisa genera oltre 14.000 €/anno di entrate stabili.",
        "chi_accede": "PMI manifatturiere, capannoni logistici e centri commerciali allacciati sotto la stessa cabina primaria.",
        "scadenza": "Incentivo ventennale attivo + fondo PNRR 40% a fondo perduto per comuni sotto i 5.000 abitanti.",
        "azione": "Identificare il codice della cabina primaria dalla bolletta elettrica e censire i metri quadri utili di tetto.",
        "nota_oa": "Studio di prefattibilità tecnico-giuridico gestito in sinergia tra Enertekno e Obiettivo Ambiente."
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
                    "⚡ *DESK ENERGETICO ENERTEKNO & OBIETTIVO AMBIENTE*\n\n"
                    "Comandi rapidi per consultare le opportunità attive:\n\n"
                    "🔍 `/cerca <parola>` : cerca bandi e misure (es. `/cerca fotovoltaico`)\n"
                    "📊 `/focus` : ricevi la scheda operativa di una misura attiva\n"
                    "📞 `/contatti` : recapiti diretti per perizie e supporto tecnico"
                )
                invia_telegram(chat_id, guida)

            elif testo.startswith("/cerca"):
                termine = testo.replace("/cerca", "").strip()
                if not termine:
                    invia_telegram(chat_id, "⚠️ Indica cosa cercare. Esempio: `/cerca fotovoltaico`")
                else:
                    risultati = cerca_archivio(termine, limite=2)
                    if not risultati:
                        invia_telegram(chat_id, f"Nessuna scheda archiviata trovata per: *{termine}*.")
                    else:
                        invia_telegram(chat_id, f"🔎 *Trovati {len(risultati)} risultati per '{termine}':*")
                        for tit, corpo in risultati:
                            invia_telegram(chat_id, f"{corpo[:1200]}")

            elif testo.startswith("/focus"):
                f = random.choice(FOCUS_SETTIMANALI)
                scheda_focus = (
                    f"⚡ *{f['titolo']}*\n"
                    f"_{f['ente']}_\n\n"
                    f"💰 *Il vantaggio economico:*\n{f['sintesi_vantaggio']}\n\n"
                    f"📈 *Esempio di calcolo:* {f['esempio_rientro']}\n\n"
                    f"🏢 *Chi può accedere:* {f['chi_accede']}\n\n"
                    f"🎯 *Cosa fare subito:* {f['azione']}"
                )
                invia_telegram(chat_id, scheda_focus)

            elif testo.startswith("/contatti"):
                recapito = (
                    "📞 *DESK TECNICO ENERTEKNO & OBIETTIVO AMBIENTE*\n\n"
                    f"💬 WhatsApp Desk Tecnico: +{WHATSAPP_NUMERO}\n"
                    "✉️ Email: desk@enertekno.it | sostenibilita@obiettivoambiente.com"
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
                f"🌍 *OBIETTIVO AMBIENTE | NOTA STRATEGICA*\n\n"
                f"🏛 *{info_evento['titolo']}*\n\n"
                f"📊 *Lo scenario attuale:*\n"
                f"{info_evento['tema']}\n\n"
                f"🏢 *Priorità operativa per le imprese:*\n"
                f"{info_evento['priorita_imprese']}\n\n"
                f"💡 *Il ruolo del Desk Sostenibilità:*\n"
                f"{info_evento['azione_desk']}\n\n"
                f"#ObiettivoAmbiente #Sostenibilita #TransizioneEnergetica"
            )
            testo_wa_oa = quote(f"Salve Obiettivo Ambiente, vorrei richiedere un audit preliminare in merito a: {info_evento['titolo']}")
            tastiera_oa = {
                "inline_keyboard": [
                    [{"text": "💬 Richiedi Assessment Energetico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}]
                ]
            }
            invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

        if CANALI.get("PMI_ENERTEKNO"):
            msg_ek = (
                f"⚡ *ENERTEKNO | OSSERVATORIO ENERGIA*\n\n"
                f"🌱 *Oggi: {info_evento['titolo']}*\n\n"
                f"📊 *Il punto pratico per le aziende:*\n"
                f"{info_evento['tema']}\n\n"
                f"🎯 *L'intervento a massimo rendimento:*\n"
                f"{info_evento['priorita_imprese']}\n\n"
                f"⚙️ *Azione immediata:*\n"
                f"{info_evento['azione_desk']}\n\n"
                f"#Enertekno #EfficienzaEnergetica #Fotovoltaico"
            )
            testo_wa_ek = quote(f"Salve Enertekno, vorrei valutare un piano di efficientamento in occasione della {info_evento['titolo']}")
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
# GESTIONE SCADENZE NORMATIVE RICORRENTI (OGGI E PREAVVISO -7 GG)
# -------------------------------------------------------------
def verifica_scadenze_normative():
    """Controlla se oggi o tra 7 giorni cade un adempimento energetico/fiscale ricorrente."""
    oggi = datetime.now()
    tra_7_giorni = oggi + timedelta(days=7)
    anno = oggi.strftime("%Y")
    inviata = False

    controlli = [
        (oggi.strftime("%m-%d"), "OGGI SCADE (ULTIMO GIORNO UTILE)", "oggi"),
        (tra_7_giorni.strftime("%m-%d"), "PREAVVISO SCADENZA (MANCANO 7 GIORNI)", "preavviso7gg")
    ]

    for data_chiave, etichetta_urgenza, suffisso in controlli:
        if data_chiave in SCADENZE_NORMATIVE_RICORRENTI:
            scad = SCADENZE_NORMATIVE_RICORRENTI[data_chiave]
            id_db = f"scadenza_{anno}_{data_chiave}_{suffisso}"

            if elemento_gia_notificato(id_db):
                continue

            print(f"\n⏰ [SCADENZA NORMATIVA RILEVATA] {etichetta_urgenza}: {scad['titolo']}")

            msg = (
                f"⏰ *ALERT ADEMPIMENTI | {etichetta_urgenza}*\n\n"
                f"📌 *{scad['titolo']}*\n\n"
                f"🏢 *Chi riguarda:*\n{scad['chi_riguarda']}\n\n"
                f"📋 *Cosa prevede l'obbligo:*\n{scad['cosa_succede']}\n\n"
                f"🎯 *Cosa fare subito:*\n{scad['azione_immediata']}\n\n"
                f"#ScadenzeEnergia #Adempimenti #Enertekno #ObiettivoAmbiente"
            )
            testo_wa = quote(f"Salve, vorrei supporto tecnico per l'adempimento in scadenza: {scad['titolo']}")
            tastiera = {
                "inline_keyboard": [
                    [{"text": "💬 Richiedi Supporto Tecnico Urgente", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}]
                ]
            }

            for nome_canale in scad.get("canali", []):
                if CANALI.get(nome_canale):
                    invia_telegram(CANALI[nome_canale], msg, reply_markup=tastiera)

            registra_elemento(id_db, tipologia='scadenza_normativa')
            inviata = True

    return inviata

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
    ha_tecnica = any(pt in contenuto for pt in PAROLE_TECNICHE_OPERATIVE)
    
    # Riconoscimento speciale per Manovra / Consiglio dei Ministri / DDL
    is_governo_manovra = any(k in contenuto for k in [
        "consiglio dei ministri", "cdm", "legge di bilancio", "manovra 20", "ddl bilancio", "decreto-legge"
    ])
    if is_governo_manovra and (ha_energia or ha_decarbonizzazione or any(term in contenuto for term in [
        "calore", "pompe", "bonus", "detrazion", "edilizi", "bollett", "ecobonus", "pannell", "gas", "elettric"
    ])):
        return True

    return (ha_finanza and ha_energia) or (ha_decarbonizzazione and ha_energia) or (ha_tecnica and ha_energia)

# -------------------------------------------------------------
# RACCOLTA FONTI: ISTITUZIONALI, CSEA, TERNA, BUR & STAMPA VERTICALE
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita_prioritarie = []
    novita_secondarie = []

    siti_prioritari = [
        # === 1. FONTI PRIMARIE AD ANTICIPO STRATEGICO (GOVERNO, MASE, MIMIT) ===
        {"url": "https://www.governo.it/it/notizie", "fonte": "Palazzo Chigi - Consiglio dei Ministri"},
        {"url": "https://www.mase.gov.it/comunicati", "fonte": "MASE - Sala Stampa & Decreti"},
        {"url": "https://www.mimit.gov.it/it/notizie-stampa", "fonte": "MIMIT - Notizie & Decreti Imprese"},
        {"url": "https://www.arera.it/atti-e-provvedimenti/delibere", "fonte": "ARERA - Delibere & Regolazione"},

        # === 2. ENTI TECNICI, ENERGIVORI & RETI (CSEA, TERNA) ===
        {"url": "https://www.csea.it/comunicati/", "fonte": "CSEA - Energivori, Gasivori & Perequazioni"},
        {"url": "https://www.terna.it/it/media/comunicati-stampa", "fonte": "Terna - Rete Elettrica & Mercato"},

        # === 3. BOLLETTINI UFFICIALI REGIONALI (BUR) ===
        {"url": "https://bur.regione.veneto.it/", "fonte": "BUR Regione Veneto - Delibere DGR"},
        {"url": "https://consultazioneburl.servizirl.it/", "fonte": "BURL Regione Lombardia - Atti Ufficiali"},
        {"url": "https://bur.regione.emilia-romagna.it/", "fonte": "BURERT Emilia-Romagna - Atti & Delibere"},

        # === 4. AGGREGATORI NAZIONALI & GSE ===
        {"url": "https://www.incentivi.gov.it/it/catalogo", "fonte": "Incentivi.gov.it - Catalogo Nazionale"},
        {"url": "https://www.unioncamere.gov.it/comunicazione/primo-piano", "fonte": "Unioncamere Nazionale - Bandi Voucher CCIAA"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi & Chiarimenti"},
        {"url": "https://www.mase.gov.it/bandi", "fonte": "MASE - Bandi & Avvisi"},

        # === 5. PRESIDI TERRITORIALI DIRETTI ===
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

                if len(testo) > 10 and any(k in stringa_controllo for k in [
                    'transizione energetica', 'consiglio dei ministri', 'manovra', 'bilancio',
                    'ddl', 'decreto', 'bando', 'contribut', 'fotovolt', 'energi', 'transizion',
                    'avviso', 'voucher', 'rinnovab', 'sostenibil', 'clima',
                    'accumulo', 'pompa di calore', 'agevolaz', 'intervent', 'decarbonizz',
                    'delibera', 'dgr', 'detrazion', 'energivor', 'gasivor', 'csea', 'portale', 'migrazion'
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

    # Feed RSS istituzionali + Stampa Tecnica Specializzata (per COP31, piattaforme produttori, anticipazioni)
    feed_rss = [
        {"url": "https://www.governo.it/it/feed-rss-notizie.xml", "fonte": "Governo - Comunicati CDM & Manovra"},
        {"url": "https://www.mef.gov.it/rss.xml", "fonte": "MEF - Bilancio & Fisco"},
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News & Trend"},
        {"url": "https://www.enea.it/it/stampa/news/RSS", "fonte": "ENEA - Efficienza & Decarbonizzazione"},
        {"url": "https://www.qualenergia.it/feed/", "fonte": "QualEnergia - Osservatorio Tecnico & Clima"},
        {"url": "https://www.rinnovabili.it/feed/", "fonte": "Rinnovabili - News & Tecnologie"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea - Green Deal"},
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
# VALUTAZIONE AI RESILIENTE (BANDI, MANOVRA, SCADENZE, AVVISI TECNICI)
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    pdf_bytes, nome_pdf = scarica_primo_pdf(allegati)

    prompt = f"""
    Sei il Direttore Tecnico e Commerciale di Enertekno e Obiettivo Ambiente.
    Devi tradurre atti burocratici, decreti, comunicati di Palazzo Chigi, scadenze CSEA/ENEA e avvisi tecnici in OPPORTUNITÀ CHIARE, PRATICHE E COMMERCIALI.

    Fonte: {fonte}
    Titolo originale: {titolo}
    Allegati rilevati: {json.dumps(allegati)}
    Testo:
    {testo}

    REGOLE TASSATIVE DI LINGUAGGIO & CATEGORIZZAZIONE:
    1. LINGUAGGIO DIRETTO: Nessun gergo burocratico ("ai sensi dell'art.", "nelle more"). Scrivi in modo semplice per chi legge dallo smartphone in 15 secondi.
    2. CATEGORIE AMMESSE:
       - "ANTICIPAZIONE_MANOVRA": Disegno di Legge di Bilancio, Manovra o comunicati del Consiglio dei Ministri su energia, pompe di calore, rinnovabili, detrazioni.
       - "INCENTIVO_IMPRESE": Bandi regionali/provinciali/nazionali, Transizione 5.0, CER, Conto Termico, voucher CCIAA.
       - "INCENTIVO_PRIVATI_CONDOMINI": Bandi fotovoltaico/accumulo riservati esclusivamente a privati/condomini.
       - "AVVISO_TECNICO_INSTALLATORI": Aggiornamenti piattaforme produttori (es. Huawei FusionSolar/EnergyOrb, inverter, cloud), regole connessione Terna/e-distribuzione, portale GSE.
       - "DECARBONIZZAZIONE_SCENARIO": Vertici clima (COP31), direttive UE (Case Green, CBAM, ESG), scadenze CSEA/Dogane/ENEA.
    3. Se NON riguarda energia, rinnovabili, impianti o sostenibilità: rispondi {{"pertinente": false}}

    Smistamento target:
    - Se "AVVISO_TECNICO_INSTALLATORI": compila SOLO "INSTALLATORI" e (se rilevante) "PROFESSIONISTI".
    - Se bando per PRIVATI/CONDOMINI (imprese escluse): compila SOLO "INSTALLATORI" e "PROFESSIONISTI".
    - Se "ANTICIPAZIONE_MANOVRA" o "INCENTIVO_IMPRESE" o "DECARBONIZZAZIONE_SCENARIO": compila "PMI", "INSTALLATORI", "PROFESSIONISTI".
    - Se per ENTI PUBBLICI: compila "ENTI".

    Compila il JSON:
    {{
      "pertinente": true,
      "categoria": "ANTICIPAZIONE_MANOVRA" oppure "INCENTIVO_IMPRESE" oppure "INCENTIVO_PRIVATI_CONDOMINI" oppure "AVVISO_TECNICO_INSTALLATORI" oppure "DECARBONIZZAZIONE_SCENARIO",
      "rating": 4,
      "titolo_efficace": "TITOLO BREVE IN MAIUSCOLO (es: AVVISO TECNICO | MIGRAZIONE CLOUD HUAWEI FUSIONSOLAR)",
      "schede": {{
        "PMI": {{
          "sintesi_vantaggio": "Cosa prevede la novità, l'incentivo o l'adempimento in modo semplice e chiaro",
          "esempio_rientro": "Impatto economico stimato o risparmio sui costi energetici",
          "chi_accede_in_chiaro": "A chi si rivolge (PMI, industrie, energivori, terziario)",
          "come_funziona_sportello": "Stato dell'iter, modalità di accesso o scadenza",
          "cosa_fare_ora": "Consiglio pratico su cosa fare oggi"
        }},
        "INSTALLATORI": {{
          "opportunita_cantieri": "Quali impianti, tecnologie o portali sono interessati",
          "leva_per_vendere": "Come usare l'informazione con i clienti o per gestire l'assistenza post-vendita",
          "iter_pratiche": "Passaggi tecnici da compiere sul portale o in cantiere",
          "scadenza": "Date limite o entrata in vigore"
        }},
        "PROFESSIONISTI": {{
          "quadro_normativo": "Inquadramento giuridico o tecnico",
          "perizie_asseverazioni": "Requisiti tecnici, diagnosi o asseverazioni richieste",
          "cumulo_incentivi": "Eventuali impatti su altre agevolazioni o obblighi",
          "scadenza": "Scadenze operative"
        }},
        "ENTI": {{
          "opportunita_pa": "Fondi o misure previste per la Pubblica Amministrazione",
          "azione_rup": "Cosa deve monitorare l'Ufficio Tecnico",
          "scadenza": "Tempistiche"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome file leggibile", "url": "https://..."}}]
    }}
    """

    client = genai.Client(api_key=GEMINI_API_KEY)

    parti_contenuto = []
    if pdf_bytes:
        parti_contenuto.append(types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"))
        prompt += f"\n[Nota: analizza con priorità le tabelle e i requisiti del PDF '{nome_pdf}']"
    parti_contenuto.append(prompt)

    for mod in MODELLI_DISPONIBILI:
        try:
            print(f"    [AI Multimodale] Elaborazione con {mod} (PDF: {pdf_bytes is not None})...")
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
    titolo_box = dati.get("titolo_efficace", "NUOVA OPPORTUNITÀ ENERGETICA").upper()
    allegati = dati.get("documenti_utili", [])

    allegati_str = ""
    if allegati:
        allegati_str = "\n📄 *Documenti allegati:*\n" + "".join(
            f"• [{doc.get('nome', 'Scarica il file')}]({doc.get('url')})\n" for doc in allegati
        )

    avviso_bozza = ""
    if categoria == "ANTICIPAZIONE_MANOVRA":
        avviso_bozza = (
            "⚠️ *ATTENZIONE: BOZZA NON ANCORA DEFINITIVA*\n"
            "_Questo provvedimento è un Disegno di Legge approvato dal Governo: deve ancora essere discusso dal Parlamento e potrebbe subire modifiche prima dell'approvazione finale. Non è ancora operativo._\n\n"
        )

    # 1A. CANALE DIRETTO ENERTEKNO - PMI
    if "PMI" in schede and CANALI.get("PMI_ENERTEKNO"):
        s = schede["PMI"]
        msg_ek = (
            f"⚡ *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"📋 *Cosa prevede:*\n"
            f"{s.get('sintesi_vantaggio')}\n\n"
            f"📈 *Impatto economico stimato:*\n"
            f"{s.get('esempio_rientro')}\n\n"
            f"🏢 *Chi riguarda:*\n"
            f"{s.get('chi_accede_in_chiaro')}\n\n"
            f"⏱ *Stato & Tempistiche:*\n"
            f"{s.get('come_funziona_sportello')}\n\n"
            f"🎯 *Cosa fare adesso:*\n"
            f"{s.get('cosa_fare_ora')}\n"
            f"{allegati_str}\n"
            f"#Enertekno #TransizioneEnergetica"
        )
        testo_wa_ek = quote(f"Salve Enertekno, vorrei chiarimenti su: {titolo_box}")
        tastiera_ek = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Info al Desk Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_ek}"}],
                [{"text": "🌐 Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PMI_ENERTEKNO"], msg_ek, reply_markup=tastiera_ek)
        salva_scheda_archivio(url_fonte + "_PMI", titolo_box, "PMI", msg_ek)

    # 1B. CANALE OBIETTIVO AMBIENTE
    if "PMI" in schede and CANALI.get("OBIETTIVO_AMBIENTE"):
        s = schede["PMI"]
        msg_oa = (
            f"🏢 *OBIETTIVO AMBIENTE | OSSERVATORIO ENERGIA & AMBIENTE*\n\n"
            f"⚡ *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"📜 *Sintesi:*\n"
            f"{s.get('sintesi_vantaggio')}\n\n"
            f"🏭 *Perimetro aziendale:*\n"
            f"{s.get('chi_accede_in_chiaro')}\n\n"
            f"📈 *Valutazione economica:*\n"
            f"{s.get('esempio_rientro')}\n\n"
            f"⏱ *Tempistiche:*\n"
            f"{s.get('come_funziona_sportello')}\n\n"
            f"⚖️ *Indicazione strategica Desk Energia:*\n"
            f"{s.get('cosa_fare_ora')}\n"
            f"{allegati_str}\n"
            f"#ObiettivoAmbiente #NormativaEnergia #Sostenibilita"
        )
        testo_wa_oa = quote(f"Salve Obiettivo Ambiente, vorrei chiarimenti su: {titolo_box}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Chiedi al Desk Sostenibilità", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_oa}"}],
                [{"text": "🌐 Comunicato & Fonte", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    # 2. CANALE INSTALLATORI
    if "INSTALLATORI" in schede and CANALI.get("INSTALLATORI"):
        s = schede["INSTALLATORI"]
        intestazione_inst = "⚠️ *AVVISO TECNICO PIATTAFORME & IMPIANTI*" if categoria == "AVVISO_TECNICO_INSTALLATORI" else "🔧 *RADAR TECNICO & PROSPETTIVE CANTIERI*"
        msg_inst = (
            f"{intestazione_inst}\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"⚙️ *Tecnologie e portali interessati:*\n"
            f"{s.get('opportunita_cantieri')}\n\n"
            f"💼 *Impatto operativo / commerciale:*\n"
            f"{s.get('leva_per_vendere')}\n\n"
            f"📋 *Cosa fare sul portale / in cantiere:*\n"
            f"{s.get('iter_pratiche')}\n\n"
            f"⏳ *Tempistiche:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#InstallatoriTech #Fotovoltaico #Impianti"
        )
        testo_wa_inst = quote(f"Salve Enertekno, vorrei supporto tecnico su: {titolo_box}")
        tastiera_inst = {
            "inline_keyboard": [
                [{"text": "💬 Confronto Tecnico WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_inst}"}],
                [{"text": "🌐 Fonte Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["INSTALLATORI"], msg_inst, reply_markup=tastiera_inst)
        salva_scheda_archivio(url_fonte + "_INST", titolo_box, "INSTALLATORI", msg_inst)

    # 3. CANALE PROFESSIONISTI
    if "PROFESSIONISTI" in schede and CANALI.get("PROFESSIONISTI"):
        s = schede["PROFESSIONISTI"]
        msg_prof = (
            f"📐 *ANALISI NORMATIVA & TECNICA*\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"⚖️ *Quadro normativo:*\n"
            f"{s.get('quadro_normativo')}\n\n"
            f"📑 *Impatto su asseverazioni e diagnosi:*\n"
            f"{s.get('perizie_asseverazioni')}\n\n"
            f"🔄 *Compatibilità e obblighi:* {s.get('cumulo_incentivi')}\n"
            f"⏳ *Scadenze:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#ProfessionistiEnergia #QuadroNormativo"
        )
        testo_wa_prof = quote(f"Salve Enertekno, vorrei approfondire gli sviluppi normativi per: {titolo_box}")
        tastiera_prof = {
            "inline_keyboard": [
                [{"text": "💬 Collabora con il Desk Tecnico", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_prof}"}],
                [{"text": "🌐 Testo Ufficiale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["PROFESSIONISTI"], msg_prof, reply_markup=tastiera_prof)

    # 4. CANALE ENTI
    if "ENTI" in schede and CANALI.get("ENTI"):
        s = schede["ENTI"]
        msg_enti = (
            f"🏛 *FONDI & SCENARIO PER LA PUBBLICA AMMINISTRAZIONE*\n\n"
            f"📌 *{titolo_box}*\n"
            f"_{fonte_originale}_\n\n"
            f"{avviso_bozza}"
            f"💶 *Dotazione e ambiti PA:*\n"
            f"{s.get('opportunita_pa')}\n\n"
            f"⏱ *Indicazioni per gli Uffici Tecnici / RUP:*\n"
            f"{s.get('azione_rup')}\n\n"
            f"⏳ *Previsione attuativa:* {s.get('scadenza')}\n"
            f"{allegati_str}\n"
            f"#FondiComuni #TransizionePA"
        )
        testo_wa_enti = quote(f"Salve Enertekno, chiediamo chiarimenti per l'Ente in merito a: {titolo_box}")
        tastiera_enti = {
            "inline_keyboard": [
                [{"text": "💬 Assistenza RUP WhatsApp", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa_enti}"}],
                [{"text": "🌐 Fonte Istituzionale", "url": url_fonte}]
            ]
        }
        invia_telegram(CANALI["ENTI"], msg_enti, reply_markup=tastiera_enti)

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
            f"🏢 *OBIETTIVO AMBIENTE | FOCUS TECNICO SETTIMANALE*\n\n"
            f"⚡ *{focus_scelto['titolo']}*\n"
            f"_{focus_scelto['ente']}_\n\n"
            f"💶 *L'opportunità:* {focus_scelto['sintesi_vantaggio']}\n\n"
            f"📈 *Esempio di calcolo:* {focus_scelto['esempio_rientro']}\n\n"
            f"🏭 *Aziende ammesse:* {focus_scelto['chi_accede']}\n\n"
            f"⏱ *Stato misura:* {focus_scelto['scadenza']}\n\n"
            f"🎯 *Cosa fare subito:* {focus_scelto['azione']}\n\n"
            f"⚖️ *Supporto Obiettivo Ambiente:* {focus_scelto['nota_oa']}\n\n"
            f"#ObiettivoAmbiente #FocusEnergia #TransizioneEnergetica"
        )
        testo_wa = quote(f"Salve, vi contatto tramite Obiettivo Ambiente per il Focus: {focus_scelto['titolo']}")
        tastiera_oa = {
            "inline_keyboard": [
                [{"text": "💬 Richiedi Pre-screening Gratuito", "url": f"https://wa.me/{WHATSAPP_NUMERO}?text={testo_wa}"}]
            ]
        }
        invia_telegram(CANALI["OBIETTIVO_AMBIENTE"], msg_oa, reply_markup=tastiera_oa)

    if CANALI.get("PMI_ENERTEKNO"):
        msg_ek = (
            f"⚡ *ENERTEKNO | FOCUS OPERATIVO SETTIMANALE*\n\n"
            f"📌 *{focus_scelto['titolo']}*\n"
            f"_{focus_scelto['ente']}_\n\n"
            f"💰 *Il vantaggio economico:*\n{focus_scelto['sintesi_vantaggio']}\n\n"
            f"📈 *Esempio di rientro:* {focus_scelto['esempio_rientro']}\n\n"
            f"🏢 *Requisiti di accesso:* {focus_scelto['chi_accede']}\n\n"
            f"🎯 *Cosa fare subito:* {focus_scelto['azione']}\n\n"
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

    # 3. CONTROLLO SCADENZE NORMATIVE & ADEMPIMENTI RICORRENTI (OGGI + PREAVVISO 7 GG)
    pubblicata_scadenza = verifica_scadenze_normative()

    # 4. SCANSIONE WEB, RSS, CSEA, BUR & STAMPA VERTICALE
    voci = estrai_novita_fonti()
    print(f"\nScansione completata: trovati {len(voci)} elementi complessivi.\n")

    conteggio_inviati = (1 if pubblicata_ricorrenza else 0) + (1 if pubblicata_scadenza else 0)
    chiamate_ai_effettuate = 0
    MAX_CHIAMATE_AI = 6  
    TARGET_INVII = 3     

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

    # 5. CONTROLLO FALLBACK SETTIMANALE
    if conteggio_inviati == 0:
        invii_recenti = notifiche_inviate_ultimi_giorni(giorni=7)
        print(f"\nVerifica attività: {invii_recenti} notifiche inviate negli ultimi 7 giorni.")
        if invii_recenti == 0:
            esegui_focus_settimanale()
            conteggio_inviati += 1

    print(f"\n=== Ciclo terminato. Nuove schede inoltrate: {conteggio_inviati} ===")

if __name__ == "__main__":
    avvia_agente()
