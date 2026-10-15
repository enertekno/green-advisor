import os
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
import google.generativeai as genai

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
# MOTORE DI SCRAPING E FEED
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita = []
    
    # --- 1. FONTI RSS (Gazzetta, MIMIT, GSE) ---
    feed_rss = [
        {"url": "https://www.gazzettaufficiale.it/rss/SG", "fonte": "Gazzetta Ufficiale"},
        {"url": "https://www.mimit.gov.it/it/incentivi?format=feed&type=rss", "fonte": "MIMIT - Incentivi"},
        {"url": "https://www.gse.it/_layouts/15/GSE_RSS/RSSNewsDati.aspx", "fonte": "GSE - News"}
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
            print(f"Errore feed {feed['fonte']}: {e}")

    # --- 2. FONTI WEB (ENEA e Regioni) ---
    siti_web = [
        {"url": "https://www.enea.it/it/stampa/news", "fonte": "ENEA - News"},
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
            
            # Trova i primi 4 link che assomigliano a bandi o news
            link_trovati = 0
            for tag_a in soup.find_all('a', href=True):
                href = tag_a['href']
                testo_link = tag_a.get_text(strip=True)
                
                # Filtro basilare per ignorare link generici del menu
                if len(testo_link) > 20 and ('bando' in href.lower() or 'news' in href.lower() or 'opportunita' in href.lower() or 'avviso' in href.lower() or 'contribut' in href.lower()):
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
            print(f"Errore scraping {sito['fonte']}: {e}")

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
    - Energie rinnovabili (fotovoltaico, CER, biometano, idrogeno, pompe di calore)
    - Economia circolare, ecodesign, gestione rifiuti
    - Aggiornamenti normativi o delibere ARERA
    - Crediti fiscali e bandi regionali, nazionali o europei su temi green

    Rispondi ESCLUSIVAMENTE con un oggetto JSON valido.
    Se la notizia NON è pertinente, restituisci: {{"pertinente": false}}

    Se è pertinente, restituisci:
    {{
      "pertinente": true,
      "categoria": "AGEVOLAZIONE_ECONOMICA" oppure "NORMATIVA_COMPLIANCE",
      "titolo_esplicativo": "Sintesi chiara in max 10 parole",
      "ente": "Nome dell'ente erogatore (es. Regione Veneto, ENEA, MIMIT)",
      "vantaggio_o_vincolo": "Sintesi del contributo a fondo perduto o dell'obbligo",
      "termini_o_scadenze": "Data di scadenza o decorrenza",
      "impatto_operativo_pmi": "Cosa deve fare l'azienda",
      "documenti_utili": [{{"nome": "Nome file", "url": "https://..."}}]
    }}
    """

    try:
        model = genai.GenerativeModel("gemini-1.5-flash", generation_config={"response_mime_type": "application/json"})
        res = model.generate_content(prompt)
        return json.loads(res.text)
    except Exception as e:
        print(f"Errore Gemini: {e}")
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
    
    # ---------------------------------------------------------
    # TEST FORZATO: Questo invia un messaggio di prova per confermare
    # che la connessione al canale Telegram funzioni correttamente.
    # Puoi commentarlo (aggiungendo #) dopo il primo invio.
    # ---------------------------------------------------------
    # requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": "✅ *AGGIORNAMENTO AGENTE:* Ora monitoro ENEA e 8 Regioni italiane (VEN, TAA, FVG, LOM, PIE, EMR, MAR, TOS).", "parse_mode": "Markdown"})
    
    voci = estrai_novita_fonti()
    print(f"Trovati {len(voci)} elementi complessivi da analizzare.")

    for voce in voci:
        id_elemento = voce["id"]
        if elemento_gia_notificato(id_elemento):
            continue

        print(f"Analizzo: {voce['titolo'][:50]}... ({voce['fonte']})")
        testo, allegati = analizza_pagina(voce["link"])
        
        if not testo:
            registra_elemento(id_elemento)
            continue

        valutazione = valuta_documento_con_ai(voce["titolo"], voce["fonte"], testo, allegati)

        if valutazione.get("pertinente"):
            print(">>> NOVITÀ GREEN TROVATA! Invio Telegram in corso...")
            inoltra_a_telegram(valutazione, voce["link"], voce["fonte"])
        else:
            print("Elemento scartato.")
        
        registra_elemento(id_elemento)

if __name__ == "__main__":
    avvia_agente()
