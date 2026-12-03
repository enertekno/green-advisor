import os
import re
import csv
import time
import urllib3
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from datetime import datetime

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# =============================================================
# CONFIGURAZIONE TERRITORIALE COMPLETA (NORD ITALIA - 6 REGIONI)
# =============================================================
PROVINCE_TARGET = [
    # VENETO (7)
    {"nome": "Treviso", "osm": "Treviso", "sigla": "TV", "regione": "Veneto"},
    {"nome": "Padova", "osm": "Padova", "sigla": "PD", "regione": "Veneto"},
    {"nome": "Venezia", "osm": "Venezia", "sigla": "VE", "regione": "Veneto"},
    {"nome": "Vicenza", "osm": "Vicenza", "sigla": "VI", "regione": "Veneto"},
    {"nome": "Verona", "osm": "Verona", "sigla": "VR", "regione": "Veneto"},
    {"nome": "Belluno", "osm": "Belluno", "sigla": "BL", "regione": "Veneto"},
    {"nome": "Rovigo", "osm": "Rovigo", "sigla": "RO", "regione": "Veneto"},

    # EMILIA-ROMAGNA (9)
    {"nome": "Bologna", "osm": "Bologna", "sigla": "BO", "regione": "Emilia-Romagna"},
    {"nome": "Modena", "osm": "Modena", "sigla": "MO", "regione": "Emilia-Romagna"},
    {"nome": "Reggio Emilia", "osm": "Reggio nell'Emilia", "sigla": "RE", "regione": "Emilia-Romagna"},
    {"nome": "Parma", "osm": "Parma", "sigla": "PR", "regione": "Emilia-Romagna"},
    {"nome": "Piacenza", "osm": "Piacenza", "sigla": "PC", "regione": "Emilia-Romagna"},
    {"nome": "Ferrara", "osm": "Ferrara", "sigla": "FE", "regione": "Emilia-Romagna"},
    {"nome": "Ravenna", "osm": "Ravenna", "sigla": "RA", "regione": "Emilia-Romagna"},
    {"nome": "Forlì-Cesena", "osm": "Forlì-Cesena", "sigla": "FC", "regione": "Emilia-Romagna"},
    {"nome": "Rimini", "osm": "Rimini", "sigla": "RN", "regione": "Emilia-Romagna"},

    # LOMBARDIA (12)
    {"nome": "Brescia", "osm": "Brescia", "sigla": "BS", "regione": "Lombardia"},
    {"nome": "Bergamo", "osm": "Bergamo", "sigla": "BG", "regione": "Lombardia"},
    {"nome": "Milano", "osm": "Milano", "sigla": "MI", "regione": "Lombardia"},
    {"nome": "Monza e della Brianza", "osm": "Monza e della Brianza", "sigla": "MB", "regione": "Lombardia"},
    {"nome": "Mantova", "osm": "Mantova", "sigla": "MN", "regione": "Lombardia"},
    {"nome": "Cremona", "osm": "Cremona", "sigla": "CR", "regione": "Lombardia"},
    {"nome": "Como", "osm": "Como", "sigla": "CO", "regione": "Lombardia"},
    {"nome": "Lecco", "osm": "Lecco", "sigla": "LC", "regione": "Lombardia"},
    {"nome": "Varese", "osm": "Varese", "sigla": "VA", "regione": "Lombardia"},
    {"nome": "Pavia", "osm": "Pavia", "sigla": "PV", "regione": "Lombardia"},
    {"nome": "Lodi", "osm": "Lodi", "sigla": "LO", "regione": "Lombardia"},
    {"nome": "Sondrio", "osm": "Sondrio", "sigla": "SO", "regione": "Lombardia"},

    # FRIULI-VENEZIA GIULIA (4)
    {"nome": "Udine", "osm": "Udine", "sigla": "UD", "regione": "Friuli-Venezia Giulia"},
    {"nome": "Pordenone", "osm": "Pordenone", "sigla": "PN", "regione": "Friuli-Venezia Giulia"},
    {"nome": "Trieste", "osm": "Trieste", "sigla": "TS", "regione": "Friuli-Venezia Giulia"},
    {"nome": "Gorizia", "osm": "Gorizia", "sigla": "GO", "regione": "Friuli-Venezia Giulia"},

    # TRENTINO-ALTO ADIGE (2)
    {"nome": "Trento", "osm": "Trento", "sigla": "TN", "regione": "Trentino-Alto Adige"},
    {"nome": "Bolzano", "osm": "Bolzano - Bozen", "sigla": "BZ", "regione": "Trentino-Alto Adige"},

    # PIEMONTE (8)
    {"nome": "Torino", "osm": "Torino", "sigla": "TO", "regione": "Piemonte"},
    {"nome": "Cuneo", "osm": "Cuneo", "sigla": "CN", "regione": "Piemonte"},
    {"nome": "Novara", "osm": "Novara", "sigla": "NO", "regione": "Piemonte"},
    {"nome": "Alessandria", "osm": "Alessandria", "sigla": "AL", "regione": "Piemonte"},
    {"nome": "Asti", "osm": "Asti", "sigla": "AT", "regione": "Piemonte"},
    {"nome": "Biella", "osm": "Biella", "sigla": "BI", "regione": "Piemonte"},
    {"nome": "Vercelli", "osm": "Vercelli", "sigla": "VC", "regione": "Piemonte"},
    {"nome": "Verbano-Cusio-Ossola", "osm": "Verbano-Cusio-Ossola", "sigla": "VB", "regione": "Piemonte"},
]

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter"
]

SIGLE_PROVINCE = [p["sigla"] for p in PROVINCE_TARGET]
CSV_OUTPUT = "lead_enertekno.csv"
PROVINCE_PER_ESECUZIONE = 6  # 6 province veloci per esecuzione (7 cicli coprono tutte le 42 province)

HEADERS = {"User-Agent": "EnerTekno-Research-Bot/1.0 (desk@enertekno.it)"}

# =============================================================
# 1. RADAR ELENCHI PUBBLICI CSEA (CON FIX SSL)
# =============================================================
def estrai_da_csea():
    print("=== [1/2] Scansione Elenchi Pubblici CSEA (Energivore & Gasivore) ===")
    url_elenchi = [
        "https://www.csea.it/elettricita/imprese-a-forte-consumo-di-energia-elettrica/",
        "https://www.csea.it/gas/imprese-a-forte-consumo-di-gas-naturale/"
    ]
    leads_csea = []

    for page_url in url_elenchi:
        tipo = "Elettrivora CSEA" if "elettricita" in page_url else "Gasivora CSEA"
        try:
            r = requests.get(page_url, headers=HEADERS, timeout=20, verify=False)
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"]
                testo = a.get_text(strip=True)
                if any(ext in href.lower() for ext in [".csv", ".xlsx", ".xls", ".pdf"]) and any(
                    k in (href + testo).lower() for k in ["elenco", "energivor", "gasivor", "imprese"]
                ):
                    file_url = urljoin(page_url, href)
                    print(f"  -> Trovato file pubblico CSEA ({tipo}): {file_url}")
                    leads_csea.append({
                        "fonte": tipo,
                        "regione": "Nord Italia (6 Regioni)",
                        "settore": "Energivora / Gasivora (Obbligo Diagnosi & Condizionalità Green)",
                        "ragione_sociale": f"File Ufficiale CSEA: {testo[:80]}",
                        "comune_provincia": ", ".join(SIGLE_PROVINCE),
                        "sito_web": file_url,
                        "email": "",
                        "telefono": "",
                        "note_commerciali": "Scaricare il file e filtrare per le 42 province target"
                    })
        except Exception as e:
            print(f"  [WARN] Errore lettura CSEA ({page_url}): {e}")

    return leads_csea

# =============================================================
# 2. ESTRAZIONE IMPRESE DA OPENSTREETMAP (MULTI-SERVER VELOCE)
# =============================================================
def estrai_contatti_da_sito(url):
    if not url:
        return "", ""
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = requests.get(url, headers=HEADERS, timeout=7, verify=False)
        testo = r.text
        emails = set(re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", testo))
        emails_pulite = [
            e for e in emails
            if not any(x in e.lower() for x in ["sentry", "example", "wix", "wordpress", ".png", ".jpg", "privacy", "pec.it"])
        ]
        tel_match = re.findall(r"(?:\+39\s?)?0\d{1,3}[\s.-]?\d{5,8}", testo)
        email_str = ", ".join(sorted(emails_pulite)[:2])
        tel_str = tel_match[0].strip() if tel_match else ""
        return email_str, tel_str
    except Exception:
        return "", ""

def interroga_overpass(prov_dict):
    nome_display = prov_dict["nome"]
    nome_osm = prov_dict["osm"]
    print(f"  -> Interrogazione OpenStreetMap: {nome_display} ({prov_dict['sigla']} - {prov_dict['regione']})...")

    # Query ottimizzata (corrispondenza esatta senza regex pesanti)
    query = f"""
    [out:json][timeout:30];
    area["name"="{nome_osm}"]["admin_level"="6"]->.searchArea;
    (
      way["industrial"]["name"](area.searchArea);
      node["industrial"]["name"](area.searchArea);
      way["building"="warehouse"]["name"](area.searchArea);
      node["tourism"="hotel"]["name"](area.searchArea);
      way["tourism"="hotel"]["name"](area.searchArea);
    );
    out center tags 60;
    """

    for endpoint in OVERPASS_ENDPOINTS:
        try:
            resp = requests.post(
                endpoint,
                data={"data": query},
                headers=HEADERS,
                timeout=35
            )
            if resp.status_code == 200:
                dati = resp.json().get("elements", [])
                print(f"     [OK] Trovati {len(dati)} elementi grezzi su {nome_display}")
                return dati
        except Exception:
            continue

    print(f"     [WARN] Nessun server Overpass ha risposto in tempo su {nome_display}")
    return []

def classifica_settore(tags):
    ind = tags.get("industrial", "").lower()
    nome = tags.get("name", "").lower()
    if any(k in ind + " " + nome for k in ["food", "past", "aliment", "dolci", "caseif", "carni", "avicol", "cantine", "vin"]):
        return "Agroalimentare (Pastifici / Alimentare / Dolciaria / Avicola)"
    if tags.get("building") == "warehouse" or any(k in nome for k in ["logist", "freddo", "frigo", "trasport"]):
        return "Logistica & Magazzini / Catena del Freddo"
    if tags.get("tourism") == "hotel":
        return "Hotel & Terziario"
    return "Manifatturiero (Metalli / Plastica / Gomma / Farmaceutica / Meccanica)"

def seleziona_lotto_province():
    """Ruota 6 province per esecuzione così da completare in ~1 minuto senza errori 502."""
    giorno_anno = datetime.now().timetuple().tm_yday
    tot_blocchi = len(PROVINCE_TARGET) // PROVINCE_PER_ESECUZIONE
    blocco = giorno_anno % tot_blocchi
    inizio = blocco * PROVINCE_PER_ESECUZIONE
    fine = inizio + PROVINCE_PER_ESECUZIONE
    return PROVINCE_TARGET[inizio:fine], blocco + 1, tot_blocchi

def estrai_da_openstreetmap():
    lotto, num_lotto, tot_lotti = seleziona_lotto_province()
    print(f"\n=== [2/2] Estrazione Aziende Target da OpenStreetMap (Lotto {num_lotto}/{tot_lotti}: {len(lotto)} province) ===")
    leads = []
    nomi_visti = set()

    for prov in lotto:
        elementi = interroga_overpass(prov)
        for el in elementi:
            tags = el.get("tags", {})
            nome = tags.get("name", "").strip()
            if not nome or nome.lower() in nomi_visti:
                continue
            nomi_visti.add(nome.lower())

            sito = tags.get("website") or tags.get("contact:website") or ""
            email = tags.get("email") or tags.get("contact:email") or ""
            telefono = tags.get("phone") or tags.get("contact:phone") or ""
            comune = tags.get("addr:city") or prov["nome"]

            if sito and (not email or not telefono):
                email_sito, tel_sito = estrai_contatti_da_sito(sito)
                email = email or email_sito
                telefono = telefono or tel_sito

            if not (sito or email or telefono):
                continue

            settore = classifica_settore(tags)
            leads.append({
                "fonte": "OpenStreetMap",
                "regione": prov["regione"],
                "settore": settore,
                "ragione_sociale": nome,
                "comune_provincia": f"{comune} ({prov['sigla']})",
                "sito_web": sito,
                "email": email,
                "telefono": telefono,
                "note_commerciali": "Proporre Audit Energetico / Fotovoltaico + BESS / Conto Termico"
            })
        time.sleep(2)

    return leads

def main():
    esistenti = {}
    if os.path.exists(CSV_OUTPUT):
        with open(CSV_OUTPUT, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                esistenti[row["ragione_sociale"].lower()] = row

    nuovi = estrai_da_csea() + estrai_da_openstreetmap()
    aggiunti = 0
    for item in nuovi:
        chiave = item["ragione_sociale"].lower()
        if chiave not in esistenti:
            esistenti[chiave] = item
            aggiunti += 1

    campi = ["fonte", "regione", "settore", "ragione_sociale", "comune_provincia", "sito_web", "email", "telefono", "note_commerciali"]
    with open(CSV_OUTPUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campi)
        writer.writeheader()
        writer.writerows(esistenti.values())

    print(f"\n✅ Completato: {aggiunti} nuovi lead aggiunti (Totale in {CSV_OUTPUT}: {len(esistenti)}).")

if __name__ == "__main__":
    main()
