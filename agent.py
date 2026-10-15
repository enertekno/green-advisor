import os
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
import google.generativeai as genai
from datetime import datetime, timedelta

# -------------------------------------------------------------
# CREDENZIALI INTEGRATE
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
TELEGRAM_CHAT_ID = "-1003854827824"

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
    
    # Se oggi è venerdì (weekday = 4), controlliamo i prossimi 3 giorni
    giorni_da_controllare = 3 if oggi.weekday() == 4 else 1
    
    giornate_green = {
        "02-16": "Giornata Nazionale del Risparmio Energetico (M'illumino di Meno)",
        "03-18": "Giornata Mondiale del Riciclo",
        "03-22": "Giornata Mondiale dell'Acqua",
        "04-22": "Giornata della Terra (Earth Day)",
        "06-05": "Giornata Mondiale dell'Ambiente",
        "07-25": "Earth Overshoot Day GLOBALE (Data da verificare anno per anno)",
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
                f"🌱 Un'ottima occasione per riflettere sull'impatto ambientale delle nostre aziende e accelerare la transizione ecologica."
            )
            
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", 
                json={"chat_id": TELEGRAM_CHAT_ID, "text": messaggio, "parse_mode": "Markdown"}
            )
            print(f"Inviato promemoria per: {nome_evento}")

# -------------------------------------------------------------
# MOTORE DI SCRAPING E FEED (Fonti Aggiornate)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita = []
    
    # --- 1. FONTI RSS ---
    feed_rss = [
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"},
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News"},
        {"url": "https://ec.europa.eu/commission/presscorner/api/rss?language=it", "fonte": "Commissione Europea"}
    ]

    for feed in feed_rss:
        try:
            print(f"Lettura RSS: {feed['fonte']}")
            dati_feed = feedparser.parse(feed['url'])
            for voce in dati_feed.entries[:5]: 
                if hasattr(voce, 'link'):
                    novita.append({
                        "id": voce.link,
                        "titolo": getattr(voce, 'title', 'Nuovo Aggiornamento'),
                        "link": voce.link,
                        "fonte": feed['fonte']
                    })
        except Exception as e:
            pass

    # --- 2. FONTI WEB (Ministeri, ENEA e Regioni) ---
    siti_web = [
        # Nuovi Ministeri e Agenzie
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
            print(f"Scraping Portale: {sito['fonte']}")
            r = requests.get(sito['url'], headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
            soup = BeautifulSoup(r.text, 'html.parser')
            
            link_trovati = 0
            for tag_a in soup.find_all('a', href=True):
                href = tag_a['href']
                testo_link = tag_a.get_text(strip=True)
                
                # Cerca link che contengano parole chiave rilevanti
                if len(testo_link) > 20 and ('bando' in href.lower() or 'news' in href.lower() or 'opportunita' in href.lower() or 'avviso' in href.lower() or 'contribut' in href.lower() or 'comunicato' in href.lower()):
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
        except Exception as e:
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
            if href.lower().endswith('.pdf') or 'allegat' in href.lower() or 'decreto' in href.lower() or 'bando' in href.lower() or 'graduatoria' in href.lower():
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
# MOTORE GEMINI
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, fonte, testo, allegati):
    prompt = f"""
    Sei un analista esperto di incentivi e normative per la transizione ecologica delle PMI.
    Analizza il documento seguente proveniente da: {fonte}
    Titolo: {titolo}
    Allegati trovati: {json.dumps(allegati)}
    Corpo del testo:
    {testo}

    Compito:
    Valuta se la notizia riguarda strettamente:
    - Decarbonizzazione ed efficienza energetica
    - Energie rinnovabili (fotovoltaico, agrivoltaico, CER, biometano, idrogeno)
    - Mobilità sostenibile, ecodesign, economia circolare
    - Aggiornamenti normativi, delibere o attività del CITE
    - Crediti fiscali, fondi europei, bandi ministeriali o regionali su temi green

    Rispondi ESCLUSIVAMENTE con un oggetto JSON valido.
    Se la notizia NON è pertinente, restituisci: {{"pertinente": false}}

    Se è pertinente, restituisci:
    {{
      "pertinente": true,
      "categoria": "AGEVOLAZIONE_ECONOMICA" oppure "NORMATIVA_COMPLIANCE",
      "titolo_esplicativo": "Sintesi chiara in max 10 parole",
      "ente": "Nome dell'ente erogatore (es. MASE, Commissione Europea, Regione Veneto)",
      "vantaggio_o_vincolo": "Sintesi del contributo a fondo perduto, fondo stanziato o dell'obbligo",
      "termini_o_scadenze": "Data di scadenza, pubblicazione o decorrenza",
      "impatto_operativo_pmi": "Cosa comporta o offre all'azienda",
      "documenti_utili": [{{"nome": "Nome file", "url": "https://..."}}]
    }}
    """

    try:
        model = genai.GenerativeModel("gemini-1.5-flash", generation_config={"response_mime_type": "application/json"})
        res = model.generate_content(prompt)
        return json.loads(res.text)
    except Exception as e:
        return {"pertinente": False}

# -------------------------------------------------------------
# NOTIFICA TELEGRAM
# -------------------------------------------------------------
def inoltra_a_telegram(dati, url_fonte, fonte_originale):
    icona = "💶 BANDO / INCENTIVO" if dati.get("categoria") == "AGEVOLAZIONE_ECONOMICA" else "⚖️ AGGIORNAMENTO NORMATIVO"
    
    messaggio = (
        f"*{icona}*\n\n"
        f"📌 *Titolo:* {dati.get('titolo_esplicativo')}\n"
        f"🏛 *Ente/Fonte:* {dati.get('ente')} ({fonte_originale})\n"
        f"💰/⚠️ *Dettaglio:* {dati.get('vantaggio_o_vincolo', 'N/D')}\n"
        f"⏳ *Tempistiche:* {dati.get('termini_o_scadenze', 'N/D')}\n\n"
        f"🎯 *Impatto per le PMI:*\n{dati.get('impatto_operativo_pmi')}\n\n"
        f"🔗 [Link Ufficiale]({url_fonte})\n"
    )

    allegati = dati.get("documenti_utili", [])
    if allegati:
        messaggio += "\n📎 *Documenti allegati:*\n"
        for doc in allegati:
            messaggio += f"• [{doc.get('nome', 'Scarica')}]({doc.get('url')})\n"

    requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": messaggio, "parse_mode": "Markdown", "disable_web_page_preview": True})

# -------------------------------------------------------------
# AVVIO
# -------------------------------------------------------------
def avvia_agente():
    init_db()
    
    # Test forzato disabilitato per non creare spam giornaliero
    # requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": "✅ *AGGIORNAMENTO AGENTE...*", "parse_mode": "Markdown"})
    
    # 1. Controlla le giornate a tema
    controlla_giornate_speciali()
    
    # 2. Avvia la ricerca
    voci = estrai_novita_fonti()
    print(f"Trovati {len(voci)} elementi complessivi da analizzare.")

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
            print(">>> NOVITÀ GREEN TROVATA! Invio Telegram in corso...")
            inoltra_a_telegram(valutazione, voce["link"], voce["fonte"])
        
        registra_elemento(id_elemento)

if __name__ == "__main__":
    avvia_agente()
