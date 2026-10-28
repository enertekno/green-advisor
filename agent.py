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
# CALENDARIO DELLE RICORRENZE ENERGETICHE & AMBIENTALI
# -------------------------------------------------------------
RICORRENZE_ANNUALI = {
    "10-22": {
        "titolo": "Giornata Mondiale dell'Energia (World Energy Day)",
        "tema": "Sicurezza degli approvvigionamenti, transizione verso fonti rinnovabili e competitività delle imprese manifatturiere.",
        "priorita_imprese": "Efficienza dei cicli produttivi, autoproduzione fotovoltaica e gestione dei picchi di potenza.",
        "azione_desk": "Audit preliminare dei carichi elettrici e termici per definire il piano di decarbonizzazione aziendale."
    },
    "10-24": {
        "titolo": "Giornata Mondiale di Azione per il Clima",
        "tema": "Riduzione della Carbon Footprint e percorsi Net-Zero per le catene di fornitura industriali.",
        "priorita_imprese": "Quantificazione delle emissioni Scope 1 e Scope 2 e conformità ai criteri di sostenibilità di filiera.",
        "azione_desk": "Valutazione dell'impatto emissivo aziendale e strategie di elettrificazione dei consumi."
    },
    "02-16": {
        "titolo": "Giornata Nazionale del Risparmio Energetico (M'illumino di Meno)",
        "tema": "Cultura dell'efficienza energetica, riduzione degli sprechi occulti e razionalizzazione dei consumi.",
        "priorita_imprese": "Eliminazione consumi passivi, sensori IoT e sistemi intelligenti BEMS negli edifici produttivi.",
        "azione_desk": "Campagna di rilievi termografici e monitoraggio carichi per abbattere i costi operativi."
    },
    "03-05": {
        "titolo": "Giornata Mondiale dell'Efficienza Energetica",
        "tema": "Principio 'Energy Efficiency First' applicato ai distretti produttivi e terziari.",
        "priorita_imprese": "Sostituzione motori elettrici ad alto rendimento, recupero termico e coibentazione tecnica.",
        "azione_desk": "Diagnosi Energetica conforme alla norma UNI CEI EN 16247 con identificazione interventi a massimo ROI."
    },
    "04-22": {
        "titolo": "Giornata Mondiale della Terra (Earth Day)",
        "tema": "Tutela degli ecosistemi e transizione ecologica integrale delle attività economiche.",
        "priorita_imprese": "Integrazione fattori ESG e conformità alla tassonomia verde europea.",
        "azione_desk": "Analisi integrata salute-sicurezza-ambiente e sostenibilità per banche e committenti."
    },
    "06-05": {
        "titolo": "Giornata Mondiale dell'Ambiente (World Environment Day)",
        "tema": "Lotta all'inquinamento, bioeconomia e transizione circolare delle risorse industriali.",
        "priorita_imprese": "Recupero energetico da scarti, utilizzo di biometano e fotovoltaico su coperture industriali.",
        "azione_desk": "Screening di conformità ambientale integrato alle opportunità di incentivo per la bioedilizia."
    }
}

# -------------------------------------------------------------
# PRE-FILTRI MULTI-LIVELLO
# -------------------------------------------------------------
PAROLE_FINANZA = [
    "bando", "incentiv", "fondo perduto", "credito d'imposta", "pnrr",
    "agevolaz", "contribut", "finanziament", "avviso", "decreto",
    "bilancio", "manovra", "dpb", "voucher", "cciaa", "camera di commercio",
    "interpello", "faq", "circolare", "chiariment", "vademecum", "delibera", "dgr"
]

PAROLE_ENERGIA = [
    "transizione energetica",
    "energi", "transizione", "fotovolt", "rinnovab", "gse", "mase", "mimit",
    "biometan", "idrogen", "efficienza", "pompa di calore", "pannell",
    "comunità energet", "cer", "5.0", "decarbonizz", "sostenibil",
    "emissioni", "batterie", "accumulo", "allacci", "inverter", "diagnosi energetica",
    "conto termico", "terziario", "climatizzaz", "cogeneraz", "ecobonus", "enea", "arera"
]

PAROLE_DECARBONIZZAZIONE_TREND = [
    "transizione energetica",
    "decarbonizzaz", "carbon footprint", "scope 1", "scope 2", "scope 3",
    "cbam", "ets", "csrd", "esg", "bilancio di sostenibilità", "case green",
    "direttiva epbd", "net zero", "emissioni zero", "tassonomia ue",
    "transizione ecologica", "mix energetico", "prezzo pun", "mercato elettrico",
    "ppa", "agrivoltaico", "idrogeno verde", "biometano industriale"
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
        "requisiti": "Riduzione consumi >= 3% per stabilimento o >= 5% per processo con perizia EGE",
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
        "agevolazione": "Tariffa incentivante ventennale sull'energia condivisa + contributo PNRR fino al 40%",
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
    c.execute("SELECT id
