import os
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
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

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
                f"🌱 Un'occasione per riflettere sull'impatto ambientale e accelerare la transizione ecologica sostenibile."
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
            dati_feed = feedparser.parse(feed['url'])
            for voce in dati_feed.entries[:5]: 
                if hasattr(voce, 'link'):
                    novita.append({
                        "id": voce.link,
                        "titolo": getattr(voce, 'title', 'Nuovo Aggiornamento'),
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
        {"url": "https://www.mase.gov.it/notizie", "fonte": "MASE - Notizie e CITE"},
        {"url": "https://www.mit.gov.it/comunicazione/news", "fonte": "MIT - News e Bandi"},
        {"url": "https://www.politicheagricole.it/flex/cm/pages/ServeBLOB.php/L/IT/IDPagina/202", "fonte": "MASAF - Bandi"},
        {"url": "https://www.enea.it/it/stampa/news", "fonte": "ENEA - News"},
        
        # Regioni
        {"url": "https://bandi.regione.veneto.it/", "fonte": "Regione Veneto - Bandi"},
        {"url": "https://www.provincia.tn.it/Servizi/(argomento)/709", "fonte": "Provincia Autonoma Trento"},
        {"url": "https://bandi.regione.fvg.it/fvg/it", "fonte": "Regione FVG - Bandi"},
        {"url": "https://www.bandi.regione.lombardia.it/servizi/servizio/catalogo", "fonte": "Regione Lombardia - Bandi"},
        {"url": "https://bandi.regione.piemonte.it/contributi-finanziamenti", "fonte": "Regione Piemonte - Bandi"},
        {"url": "https://imprese.regione.emilia-romagna.it/opportunita", "fonte": "Regione Emilia-Romagna - Opportunità"},
        {"url": "https://www.regione.marche.it/Entra-in-Regione/Bandi", "fonte": "Regione Marche - Bandi"},
        {"url": "https://www.regione.toscana.it/bandi", "fonte": "Regione Toscana - Bandi"}
    ]

    for sito in siti_web:
        try:
            r = requests.get(sito['url'], headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
            soup = BeautifulSoup(r.text, 'html.parser')
            link_trovati = 0
            for tag_a in soup.find_all('a', href=True):
                href = tag_a['href']
                testo_link = tag_a.get_text(strip=True)
                
                if len(testo_link) > 20 and any(k in href.lower() for k in ['bando', 'news', 'opportunita', 'avviso', 'contribut', 'comunicato', 'transizione']):
                    if href.startswith('/'):
                        from urllib.parse import urljoin
                        href = urljoin(sito['url'], href)
                        
                    novita.append({
                        "id": href,
                        "titolo": testo_link,
                        "link": href,
                        "fonte": sito['fonte']
                    })
                    link_trovati += 1
                    if link_trovati >= 4:
                        break
        except Exception:
            pass

    return novita

def analizza_pagina(url):
    try:
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for tag_a in soup.find_all('a', href=True):
            href = tag_a['href']
            label = tag_a.get_text(strip=True)
            if href.lower().endswith('.pdf') or any(k in href.lower() for k in ['allegat', 'decreto', 'bando', 'graduatoria', 'istruzioni', 'guida']):
                if href.startswith('/'):
                    from urllib.parse import urljoin
                    href = urljoin(url, href)
                allegati.append({"titolo": label or "Scarica Documento", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo_pulito = " ".join(soup.stripped_strings)
        return testo_pulito[:15000], allegati[:5] 
    except Exception:
        return "", []

# -------------------------------------------------------------
# INTELLIGENZA GEMINI: ANALISI VERTICALE TARGET-BASED
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei il Direttore Tecnico e Finanziario di Enertekno, società leader nella consulenza energetica e transizione ecologica.
    Analizza la novità proveniente da: {fonte}
    Titolo: {titolo}
    Allegati rilevati: {json.dumps(allegati)}
    Testo:
    {testo}

    ISTRUZIONI:
    1. Valuta se la notizia riguarda strettamente: decarbonizzazione, efficienza energetica, FER (fotovoltaico, CER, biometano, idrogeno, pompe di calore), Transizione 5.0, crediti d'imposta o bandi regionali/europei.
    2. Se NON pertinente per nessuno dei target, restituisci: {{"pertinente": false}}
    3. Se PERTINENTE:
       - Assegna un "rating" intero da 1 a 5 (5 = bando imperdibile ad alto contributo/fondo perduto; 1 = adempimento secondario).
       - Per ciascun target pertinenti (tra "PMI", "INSTALLATORI", "PROFESSIONISTI", "ENTI"), compila la relativa scheda con un linguaggio specialistico adeguato:
         * PMI: focalizzati su ROI, risparmio, percentuale fondo perduto, requisiti dimensionali/ATECO e cosa fare subito.
         * INSTALLATORI: focalizzati su componenti ammessi, apertura sportello/piattaforma GSE, requisiti tecnici e argomentazioni commerciali per vendere impianti.
         * PROFESSIONISTI: cita decreti/norme esatti, vincoli DNSH, percentuali di risparmio minimo, perizie ex-ante/ex-post e regole di cumulabilità.
         * ENTI: focalizzati su risorse totali, spese ammissibili per comuni/PA, iter per il RUP e rispetto delle tempistiche di affidamento.

    Rispondi ESCLUSIVAMENTE con un JSON valido con questa struttura:
    {{
      "pertinente": true,
      "rating": 4,
      "schede": {{
        "PMI": {{
          "titolo": "Sintesi chiara e commerciale (max 10 parole)",
          "ente": "Ente erogatore",
          "agevolazione_liquidita": "Entità contributo, aliquota o credito d'imposta",
          "requisiti_accesso": "Soggetti ammessi e vincoli principali",
          "scadenza": "Scadenza bando o apertura sportello",
          "azione_immediata": "Azione pratica consigliata per l'imprenditore"
        }},
        "INSTALLATORI": {{
          "titolo": "Titolo operativo per installatori",
          "ente": "Ente/Piattaforma",
          "tecnologie_impianti": "Tecnologie incentivate e taglie ammesse",
          "stato_piattaforma": "Apertura portale GSE, click day o invio pratiche",
          "leva_commerciale": "Come proporlo ai clienti finali per chiudere contratti",
          "scadenza": "Termini per l'installazione o invio documentazione"
        }},
        "PROFESSIONISTI": {{
          "titolo": "Titolo tecnico-normativo",
          "ente": "Autorità emanante",
          "norma_riferimento": "Articolo di legge, decreto o circolare ufficiale",
          "asseverazioni_dnsh": "Parametri di efficienza certificabili, DNSH o perizie richieste",
          "cumulabilita": "Cumulabilità con altre agevolazioni",
          "scadenza": "Termini di decorrenza o perizia"
        }},
        "ENTI": {{
          "titolo": "Titolo bando per Pubblica Amministrazione",
          "ente": "Ministero / Regione / UE",
          "dotazione_copertura": "Fondo complessivo e % copertura a fondo perduto",
          "spese_ammissibili": "Interventi ammessi su edifici pubblici o territorio",
          "ruolo_rup": "Indicazioni pratiche per il RUP e l'ufficio tecnico",
          "scadenza": "Scadenza per la candidatura o aggiudicazione"
        }}
      }},
      "documenti_utili": [{{"nome": "Nome documento", "url": "https://..."}}]
    }}
    (Compila nell'oggetto "schede" solo i target a cui la notizia è realmente utile).
    """

    try:
        model = genai.GenerativeModel("gemini-1.5-flash", generation_config={"response_mime_type": "application/json"})
        res = model.generate_content(prompt)
        return json.loads(res.text)
    except Exception:
        return {"pertinente": False}

# -------------------------------------------------------------
# DISPATCH TELEGRAM PERSONALIZZATO CON CTA ENERTEKNO
# -------------------------------------------------------------
def invia_telegram(chat_id, testo):
    url_api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": testo,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    requests.post(url_api, json=payload)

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
            f"📌 *{s.get('titolo')}\n"
            f"🏛 *Ente erogatore:* {s.get('ente')} ({fonte_originale})\n"
            f"💰 *Agevolazione:* {s.get('agevolazione_liquidita')}\n"
            f"🏢 *Chi può accedere:* {s.get('requisiti_accesso')}\n"
            f"⏳ *Tempistiche:* {s.get('scadenza')}\n\n"
            f"🎯 *Cosa fare subito:*\n{s.get('azione_immediata')}\n\n"
            f"🔗 [Accedi alla fonte ufficiale]({url_fonte})\n"
            f"{allegati_str}\n"
            f"💡 *Vuoi sapere se la tua azienda può accedere a questo bando?*\n"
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
            f"💼 *Leva commerciale per i tuoi clienti:*\n{s.get('leva_commerciale')}\n\n"
            f"🔗 [Documentazione tecnica ufficiale]({url_fonte})\n"
            f"{allegati_str}\n"
            f"🤝 *Hai preventivi bloccati o pratiche complesse su portali GSE?*\n"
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
            f"🤝 *Collabora con Enertekno:* affianchiamo studi tecnici ed esperti di gestione energia con diagnosi strumentali ex-ante/ex-post e certificazioni."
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
            f"🏛 *Supporto specialistico al RUP:* Enertekno affianca la Pubblica Amministrazione dalla diagnosi energetica preliminare alla progettazione esecutiva."
        )
        invia_telegram(CANALI["ENTI"], msg)

# -------------------------------------------------------------
# CICLO OPERATIVO PRINCIPALE
# -------------------------------------------------------------
def avvia_agente():
    # Svuota il database per inviare subito tutte le news attuali ai 4 canali
    if os.path.exists("storico.db"):
        os.remove("storico.db")
    init_db()
    controlla_giornate_speciali()
    
    voci = estrai_novita_fonti()
    print(f"Trovati {len(voci)} elementi complessivi da esaminare.")

    for voce in voci:
        id_elemento = voce["id"]
        if elemento_gia_notificato(id_elemento):
            continue

        testo, allegati = analizza_pagina(voce["link"])
        if not testo:
            registra_elemento(id_elemento)
            continue

        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente") and valutazione.get("schede"):
            destinatari = list(valutazione["schede"].keys())
            print(f">>> NOTIZIA QUALIFICATA: {voce['titolo'][:40]} -> Rating {valutazione.get('rating')} | Target: {destinatari}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
        
        registra_elemento(id_elemento)

if __name__ == "__main__":
    avvia_agente()
