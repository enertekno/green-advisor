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
# CALENDARIO GIORNATE GREEN (Inviate a tutti i 4 canali)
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
                f"🌱 Un'ottima occasione per promuovere la sostenibilità e la transizione ecologica."
            )
            for target, chat_id in CANALI.items():
                invia_telegram(chat_id, messaggio)
            print(f"Inviato promemoria globale per: {nome_evento}")

# -------------------------------------------------------------
# RACCOLTA FONTI (Feed RSS + Pagine Istituzionali)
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
        # Sezioni operative GSE per Transizione 5.0 e Avvisi tecnici
        {"url": "https://www.gse.it/media/avvisi", "fonte": "GSE - Avvisi Operativi"},
        {"url": "https://www.gse.it/servizi-per-te/attuazione-misure-pnrr/transizione-5-0", "fonte": "GSE - Transizione 5.0"},
        
        # Ministeri ed Enti Nazionali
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
# VALUTAZIONE E SMISTAMENTO DESTINATARI CON GEMINI
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei un analista esperto di incentivi, finanza agevolata e normative per la transizione energetica.
    Analizza il documento seguente proveniente da: {fonte}
    Titolo: {titolo}
    Allegati: {json.dumps(allegati)}
    Testo:
    {testo}

    Compiti:
    1. Valuta se la notizia riguarda strettamente: decarbonizzazione, efficienza energetica, FER (fotovoltaico, CER, biometano, idrogeno), mobilità green, economia circolare, crediti d'imposta (es. Transizione 5.0) o bandi regionali/europei.
    2. Se pertinente, assegna uno o più target scegliendo tra:
       - "PMI" (Imprese, investimenti agevolati, crediti d'imposta, contributi a fondo perduto)
       - "INSTALLATORI" (Regole tecniche, piattaforme GSE operative, guide tecniche, FER, pompe di calore, allacci)
       - "PROFESSIONISTI" (Ingegneri, progettisti, commercialisti, asseverazioni, decreti attuativi)
       - "ENTI" (Comuni, province, scuole, PA, rigenerazione territoriale)

    Rispondi ESCLUSIVAMENTE con un JSON valido:
    Se NON pertinente: {{"pertinente": false}}

    Se pertinente:
    {{
      "pertinente": true,
      "destinatari": ["PMI", "INSTALLATORI"],
      "categoria": "AGEVOLAZIONE_ECONOMICA" oppure "NORMATIVA_COMPLIANCE",
      "titolo_esplicativo": "Sintesi chiara in max 10 parole",
      "ente": "Nome dell'ente erogatore (es. GSE, MASE, Regione Veneto)",
      "vantaggio_o_vincolo": "Sintesi agevolazione, aliquota o vincolo normativo",
      "termini_o_scadenze": "Scadenza o decorrenza",
      "impatto_operativo_pmi": "Cosa comporta concretamente per chi opera sul campo",
      "documenti_utili": [{{"nome": "Nome file/guida", "url": "https://..."}}]
    }}
    """

    try:
        model = genai.GenerativeModel("gemini-1.5-flash", generation_config={"response_mime_type": "application/json"})
        res = model.generate_content(prompt)
        return json.loads(res.text)
    except Exception:
        return {"pertinente": False}

# -------------------------------------------------------------
# NOTIFICA TELEGRAM MIRATA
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
    icona = "💶 BANDO / INCENTIVO" if dati.get("categoria") == "AGEVOLAZIONE_ECONOMICA" else "⚖️ AGGIORNAMENTO NORMATIVO"
    
    messaggio = (
        f"*{icona}*\n\n"
        f"📌 *Titolo:* {dati.get('titolo_esplicativo')}\n"
        f"🏛 *Ente/Fonte:* {dati.get('ente')} ({fonte_originale})\n"
        f"💰/⚠️ *Dettaglio:* {dati.get('vantaggio_o_vincolo', 'N/D')}\n"
        f"⏳ *Tempistiche:* {dati.get('termini_o_scadenze', 'N/D')}\n\n"
        f"🎯 *Impatto pratico:*\n{dati.get('impatto_operativo_pmi')}\n\n"
        f"🔗 [Link Ufficiale]({url_fonte})\n"
    )

    allegati = dati.get("documenti_utili", [])
    if allegati:
        messaggio += "\n📎 *Documenti allegati:*\n"
        for doc in allegati:
            messaggio += f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n"

    destinatari = dati.get("destinatari", ["PMI"])
    for target in destinatari:
        chat_id = CANALI.get(target)
        if chat_id:
            invia_telegram(chat_id, messaggio)
            print(f"Messaggio inoltrato al canale: {target}")

# -------------------------------------------------------------
# CICLO OPERATIVO PRINCIPALE
# -------------------------------------------------------------
def avvia_agente():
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

        if valutazione.get("pertinente"):
            print(f">>> NOVITÀ PERTINENTE: {valutazione.get('titolo_esplicativo')} -> Destinatari: {valutazione.get('destinatari')}")
            inoltra_a_canali(valutazione, voce["link"], voce["fonte"])
        
        registra_elemento(id_elemento)

if __name__ == "__main__":
    avvia_agente()
