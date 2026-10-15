import os
import json
import sqlite3
import requests
import feedparser
from bs4 import BeautifulSoup
from openai import OpenAI

# -------------------------------------------------------------
# CREDENZIALI INTEGRATE
# -------------------------------------------------------------
TELEGRAM_BOT_TOKEN = "8670220988:AAER5AkunwXHyqxZIWEUluxm5iAJgEgClog"
TELEGRAM_CHAT_ID = "-1003854827824"

# La chiave OpenAI può essere letta da variabile di ambiente o inserita qui:
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "INSERISCI_LA_TUA_OPENAI_KEY_QUI")
client = OpenAI(api_key=OPENAI_API_KEY)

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
# RACCOLTA FONTI (Gazzetta Ufficiale + Portali Istituzionali)
# -------------------------------------------------------------
def estrai_novita_fonti():
    novita = []
    
    # 1. Gazzetta Ufficiale (Serie Generale)
    try:
        gu_feed = feedparser.parse("https://www.gazzettaufficiale.it/rss/SG")
        for voce in gu_feed.entries[:10]:
            novita.append({
                "id": voce.link,
                "titolo": voce.title,
                "link": voce.link,
                "fonte": "Gazzetta Ufficiale"
            })
    except Exception as e:
        print(f"Errore lettura Gazzetta: {e}")

    # Ulteriori fonti istituzionali (MIMIT, GSE, Regioni) possono essere aggiunte qui
    return novita

def analizza_pagina(url):
    """Estrae testo ed individua link diretti a PDF tecnici, decreti e allegati"""
    try:
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        soup = BeautifulSoup(r.text, 'html.parser')
        
        allegati = []
        for tag_a in soup.find_all('a', href=True):
            href = tag_a['href']
            label = tag_a.get_text(strip=True)
            if href.lower().endswith('.pdf') or 'allegat' in href.lower() or 'decreto' in href.lower():
                if href.startswith('/'):
                    from urllib.parse import urljoin
                    href = urljoin(url, href)
                allegati.append({"titolo": label or "Scarica Documento Tecnico", "url": href})

        for s in soup(['script', 'style', 'nav', 'footer', 'header']):
            s.extract()

        testo_pulito = " ".join(soup.stripped_strings)
        return testo_pulito[:10000], allegati[:4]
    except Exception:
        return "", []

# -------------------------------------------------------------
# MOTORE AI DI CLASSIFICAZIONE
# -------------------------------------------------------------
def valuta_documento_con_ai(titolo, testo, allegati):
    prompt_sistema = """
    Sei un analista esperto di incentivi, finanza agevolata e normative per la transizione ecologica delle PMI.
    Valuta se la notizia riguarda strettamente:
    - Decarbonizzazione ed efficienza energetica
    - Energie rinnovabili (fotovoltaico, CER, biometano, idrogeno)
    - Economia circolare ed ecodesign
    - Aggiornamenti normativi, leggi di bilancio o decreti attuativi in materia energetico-ambientale
    - Crediti fiscali e bandi (es. Transizione 5.0, FESR, FSE+, Conto Termico, Sabatini Green)

    Se la notizia NON è pertinente per le aziende o i consulenti energetici, restituisci {"pertinente": false}.
    Se è pertinente, restituisci un JSON conforme allo schema.
    """

    schema_json = {
        "type": "object",
        "properties": {
            "pertinente": {"type": "boolean"},
            "categoria": {"type": "string", "enum": ["AGEVOLAZIONE_ECONOMICA", "NORMATIVA_COMPLIANCE"]},
            "titolo_esplicativo": {"type": "string"},
            "ente": {"type": "string"},
            "vantaggio_o_vincolo": {"type": "string"},
            "termini_o_scadenze": {"type": "string"},
            "impatto_operativo_pmi": {"type": "string"},
            "documenti_utili": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "nome": {"type": "string"},
                        "url": {"type": "string"}
                    }
                }
            }
        },
        "required": ["pertinente", "categoria", "titolo_esplicativo", "ente", "impatto_operativo_pmi"]
    }

    contenuto_input = f"Titolo: {titolo}\nAllegati trovati: {json.dumps(allegati)}\nCorpo:\n{testo}"

    try:
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": prompt_sistema},
                {"role": "user", "content": contenuto_input}
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "analisi_green", "schema": schema_json}
            }
        )
        return json.loads(res.choices[0].message.content)
    except Exception as e:
        print(f"Errore chiamata OpenAI: {e}")
        return {"pertinente": False}

# -------------------------------------------------------------
# NOTIFICA TELEGRAM
# -------------------------------------------------------------
def inoltra_a_telegram(dati, url_fonte):
    icona = "💶 INCENTIVO / BANDO" if dati.get("categoria") == "AGEVOLAZIONE_ECONOMICA" else "⚖️ AGGIORNAMENTO NORMATIVO"
    
    messaggio = (
        f"*{icona}*\n\n"
        f"📌 *Titolo:* {dati.get('titolo_esplicativo')}\n"
        f"🏛 *Ente:* {dati.get('ente')}\n"
        f"💰/⚠️ *Dettaglio:* {dati.get('vantaggio_o_vincolo', 'Nessun dettaglio specificato')}\n"
        f"⏳ *Tempistiche / Scadenza:* {dati.get('termini_o_scadenze', 'Immediata / Non indicata')}\n\n"
        f"🎯 *Cosa comporta per le PMI:*\n{dati.get('impatto_operativo_pmi')}\n\n"
        f"🔗 [Fonte Ufficiale]({url_fonte})\n"
    )

    allegati = dati.get("documenti_utili", [])
    if allegati:
        messaggio += "\n📎 *Regole Operative e Documenti:*\n"
        for doc in allegati:
            messaggio += f"• [{doc.get('nome', 'Scarica Allegato')}]({doc.get('url')})\n"

    url_api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": messaggio,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    requests.post(url_api, json=payload)

# -------------------------------------------------------------
# CICLO OPERATIVO
# -------------------------------------------------------------
def avvia_agente():
    init_db()
    voci = estrai_novita_fonti()
    print(f"Trovati {len(voci)} elementi da verificare.")

    for voce in voci:
        id_elemento = voce["id"]
        
        if elemento_gia_notificato(id_elemento):
            continue

        print(f"Analisi: {voce['titolo']}")
        testo, allegati = analizza_pagina(voce["link"])
        
        if not testo:
            registra_elemento(id_elemento)
            continue

        valutazione = valuta_documento_con_ai(voce["titolo"], testo, allegati)

        if valutazione.get("pertinente"):
            print("Novità rilevante trovata! Invio nel canale...")
            inoltra_a_telegram(valutazione, voce["link"])
        
        registra_elemento(id_elemento)

if __name__ == "__main__":
    avvia_agente()