# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documenti inventati delle risposte degli enti nella demo: PDF con testo, PDF «scansionati» (solo immagine), .p7m,
DOCX, ODT, XLSX, ZIP (anche annidati), email allegate. Ogni documento porta «DOCUMENTO DIMOSTRATIVO» (DEMO-R07).

I contenuti vengono da modelli (capitolato, listino, piano dei fabbisogni PSN, contratto, determina di diniego…) con
righe «Etichetta: valore» costruite dai campi degli schemi di estrazione delle campagne (``esempi/estrazione``), così
l'estrazione (spec 20) ha qualcosa da leggere. Solo librerie già dipendenze: fpdf2, Pillow (di fpdf2), zipfile.
"""
from __future__ import annotations

import io
import random
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from aco.firme import CARTELLA_FONT

MARCA = "DOCUMENTO DIMOSTRATIVO — testo inventato dalla demo di Accesso Civico Online, non proviene dall'ente"
FONT = CARTELLA_FONT / "TitilliumWeb-Regular.ttf"
FONT_B = CARTELLA_FONT / "TitilliumWeb-Bold.ttf"

# valori verosimili per i campi degli schemi (spec 20), per nome di campo
PRODOTTI = [("Microsoft 365 E3", "microsoft", "Microsoft Corporation", "Irlanda", "West Europe (Dublino)"),
            ("Microsoft Azure IaaS", "microsoft", "Microsoft Corporation", "Paesi Bassi", "West Europe (Amsterdam)"),
            ("Amazon Web Services EC2 e S3", "amazon", "Amazon Web Services EMEA SARL", "Italia", "eu-south-1 (Milano)"),
            ("Google Workspace for Education", "google", "Google Cloud Italy S.r.l.", "Germania", "europe-west3 (Francoforte)"),
            ("Oracle Cloud Infrastructure", "oracle", "Oracle Italia S.r.l.", "Italia", "eu-milan-1"),
            ("Piattaforma documentale in SaaS qualificata ACN", "altro_ue", "Fornitore UE dimostrativo S.p.A.", "Francia",
             "data center di Parigi"),
            ("Software gestionale in cloud qualificato ACN", "altro_ue", "Software house dimostrativa S.r.l.", "Italia",
             "data center di Arezzo")]
PSN = [("IaaS Private - Shared", "private_cloud", "psn", "Acilia (RM)", "Italia"),
       ("Industry Standard Housing", "housing", "psn", "Santo Stefano Ticino (MI)", "Italia"),
       ("Hybrid Cloud on PSN site", "hybrid_cloud", "psn", "Pomezia (RM)", "Italia"),
       ("Secure Public Cloud Azure", "secure_public_cloud", "microsoft", "Italy North (Milano)", "Italia"),
       ("Secure Public Cloud Google", "secure_public_cloud", "google", "europe-west8 (Milano)", "Italia"),
       ("PaaS DBaaS PSN Managed", "public_cloud_psn_managed", "oracle", "eu-milan-1", "Italia")]


def valore(campo: dict, rng: random.Random, contesto: dict) -> str | None:
    """Testo del valore di un campo per una riga del documento (None = la riga non lo dice)."""
    n, t = campo["nome"], campo["tipo"]
    prod = contesto["prodotto"]
    psn = contesto.get("psn")
    fissi = {"prodotto": prod[0], "prodotto_piattaforma": prod[0], "marchio": prod[2].split()[0],
             "fornitore_tecnologico": (psn[2] if psn else prod[1]), "fornitore_tecnologico_nome": prod[2],
             "paese_dati": (psn[4] if psn else prod[3]), "region_data_center": (psn[3] if psn else prod[4]),
             "servizio_psn": psn[0] if psn else None, "tipologia_psn": psn[1] if psn else None,
             "aggiudicatario": contesto.get("aggiudicatario"), "amministrazione": contesto.get("amministrazione"),
             "amministrazione_cf": contesto.get("cf"), "lotto": "Lotto 1", "cig_lotto": contesto.get("cig"),
             "codice_piano": contesto.get("piano"), "unita_prezzo": "canone annuo per utente",
             "codice_prodotto": f"SKU-{rng.randint(10000, 99999)}",
             "rivenditore_o_produttore": rng.choice(["rivenditore", "produttore"]),
             "giurisdizione_dichiarata": {"IT": "IT"}.get(contesto.get("giur"), contesto.get("giur") or "UE"),
             "cloud": "sì", "piano_fabbisogni_presente": "sì", "allegati_citati_ricevuti": "sì"}
    if n in fissi:
        return fissi[n]
    if t == "enum":
        return rng.choice(campo["valori"])
    if t == "importo_eur":
        return f"{rng.randint(2_000, 400_000):,}".replace(",", ".") + f",{rng.randint(0, 99):02d} €"
    if t == "numero":
        return str(rng.choice([12, 24, 36, 40, 100, 250, 1200]))
    if t == "data":
        return f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.choice([2023, 2024, 2025])}"
    if t == "booleano":
        return "sì"
    if t == "paese":
        return prod[3]
    if t == "elenco":
        return "nessuno"
    return None


def righe_campi(schema: dict | None, rng: random.Random, contesto: dict, *, righe: int = 3) -> list[str]:
    """Righe «Etichetta: valore | Etichetta: valore» per i campi ripetibili, poi una riga per ogni campo singolo."""
    if not schema:
        return []
    out = []
    ripetibili = [c for c in schema["campi"] if c.get("ripetibile")]
    singoli = [c for c in schema["campi"] if not c.get("ripetibile")]
    for i in range(righe):
        rr = random.Random(rng.random())
        if contesto.get("psn_lista"):
            contesto = {**contesto, "psn": contesto["psn_lista"][i % len(contesto["psn_lista"])]}
        coppie = [(c, valore(c, rr, contesto)) for c in ripetibili]
        testo = " | ".join(f"{c['nome'].replace('_', ' ').capitalize()}: {v}" for c, v in coppie if v)
        if contesto.get("cig"):
            testo = f"CIG {contesto['cig']} | {testo}"
        out.append(testo)
    for c in singoli:
        v = valore(c, rng, contesto)
        if v:
            out.append(f"{c['nome'].replace('_', ' ').capitalize()}: {v}")
    return out


# ---------------------------------------------------------------- testi dei modelli

def testo_documento(tipo: str, *, ente: str, cig: list[str], righe: list[str], rng: random.Random, giorno: date,
                    motivo: str | None = None) -> tuple[str, list[str]]:
    """(titolo, paragrafi) di un documento verosimile del tipo dato."""
    rif = ", ".join(cig) if cig else "non indicato"
    num = f"{rng.randint(100, 9999)}/{giorno.year}"
    intest = [ente.upper(), MARCA]
    if tipo == "capitolato":
        return (f"Capitolato tecnico - CIG {rif}", intest + [
            "1. Oggetto dell'appalto: servizi di infrastruttura e applicazioni in cloud per l'ente.",
            "2. Requisiti: servizi qualificati dall'Agenzia per la Cybersicurezza Nazionale (ACN), dati trattati "
            "in data center situati nell'Unione europea salvo diversa indicazione.",
            "3. Prodotti e localizzazione dei dati:", *righe,
            "4. Durata: 36 mesi dalla stipula, con facoltà di rinnovo per ulteriori 12 mesi.",
            "5. Livelli di servizio: disponibilità mensile non inferiore al 99,9 %."])
    if tipo == "listino":
        return (f"Listino prezzi aggiudicato - CIG {rif}", intest + [
            "Elenco dei prodotti e dei marchi con i prezzi unitari offerti in gara.", *righe,
            "Prezzi IVA esclusa; validità per l'intera durata della convenzione."])
    if tipo == "piano":
        return (f"Piano dei fabbisogni PSN - CIG {rif}", intest + [
            f"Codice del piano: {rng.choice(['AMM', 'ASL', 'COM'])}-{rng.randint(100, 999)}-PPdF-P1R2",
            "Servizi del catalogo del Polo Strategico Nazionale scelti dall'amministrazione:", *righe,
            "Le configurazioni di sicurezza, gli indirizzi e i nomi dei sistemi sono omessi (art. 5-bis c. 1 lett. a)."])
    if tipo == "contratto":
        return (f"Contratto di fornitura - CIG {rif}", intest + [
            f"Repertorio n. {num}.",
            "Art. 1 - Oggetto: fornitura in modalità cloud dei prodotti indicati all'allegato A.",
            "Art. 2 - Prodotto e localizzazione dei dati:", *righe,
            "Art. 3 - Il fornitore garantisce che i dati non sono trasferiti fuori dallo Spazio economico europeo salvo "
            "quanto indicato all'art. 2.", "Art. 4 - Corrispettivo e durata come da offerta economica aggiudicata."])
    if tipo == "determina":
        return (f"Determinazione dirigenziale n. {num}", intest + [
            f"Oggetto: affidamento del servizio in cloud, CIG {rif}.",
            "IL DIRIGENTE, visto il d.lgs. 36/2023, DETERMINA di affidare il servizio come da allegati tecnici:",
            *righe])
    if tipo == "diniego":
        return (f"Provvedimento di diniego n. {num}", intest + [
            f"Oggetto: istanza di accesso civico generalizzato, CIG {rif}.",
            f"Motivazione: {motivo or 'si nega l accesso'}.",
            "Avverso il presente provvedimento è possibile presentare richiesta di riesame al Responsabile della "
            "prevenzione della corruzione e della trasparenza entro 30 giorni (art. 5 c. 7 d.lgs. 33/2013)."])
    if tipo == "ordine":
        return (f"Ordinativo di fornitura - CIG {rif}", intest + ["Righe dell'ordinativo:", *righe])
    return (f"Comunicazione - CIG {rif}", intest + righe)


# ---------------------------------------------------------------- formati

def _pdf_base():
    from fpdf import FPDF

    class Pdf(FPDF):
        def header(self):
            self.set_font("t", "B", 8)
            self.set_text_color(190, 0, 0)
            self.multi_cell(0, 4, MARCA, align="C")
            self.set_text_color(0)
            self.ln(2)

    pdf = Pdf(format="A4")
    pdf.add_font("t", "", str(FONT))
    pdf.add_font("t", "B", str(FONT_B))
    pdf.set_margins(20, 15, 20)
    pdf.set_creator("Accesso Civico Online - DEMO")
    return pdf


def pdf_testo(titolo: str, paragrafi: list[str]) -> bytes:
    pdf = _pdf_base()
    pdf.set_title(f"{titolo} (DEMO)")
    pdf.add_page()
    pdf.set_font("t", "B", 13)
    pdf.multi_cell(0, 7, titolo)
    pdf.ln(2)
    pdf.set_font("t", "", 10)
    for p in paragrafi:
        pdf.multi_cell(0, 5, p)
        pdf.ln(1)
    return bytes(pdf.output())


def immagine_testo(titolo: str, paragrafi: list[str], *, larghezza=1240, rumore=True, seme=0) -> bytes:
    """Pagina «scansionata» in PNG: testo disegnato, leggermente ruotato e con rumore, senza strato di testo."""
    from PIL import Image, ImageDraw, ImageFont

    f = ImageFont.truetype(str(FONT), 26)
    fb = ImageFont.truetype(str(FONT_B), 34)
    img = Image.new("L", (larghezza, 1754), 248)
    d = ImageDraw.Draw(img)
    d.text((60, 40), MARCA[:90], font=f, fill=40)
    y = 110
    d.text((60, y), titolo, font=fb, fill=0)
    y += 70
    for p in paragrafi:
        riga = ""
        for parola in p.split():
            if d.textlength(riga + " " + parola, font=f) > larghezza - 140:
                d.text((60, y), riga, font=f, fill=20)
                y, riga = y + 38, parola
            else:
                riga = f"{riga} {parola}".strip()
        d.text((60, y), riga, font=f, fill=20)
        y += 50
        if y > 1650:
            break
    if rumore:
        rng = random.Random(seme)
        px = img.load()
        for _ in range(4000):
            px[rng.randrange(larghezza), rng.randrange(1754)] = rng.randrange(80, 200)
        img = img.rotate(0.6, fillcolor=248)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def pdf_scansione(titolo: str, paragrafi: list[str], *, seme=0) -> bytes:
    """PDF con la sola immagine della pagina (niente testo): l'estrazione lo tratta come scansionato (OCR)."""
    from fpdf import FPDF

    png = immagine_testo(titolo, paragrafi, seme=seme)
    pdf = FPDF(format="A4")
    pdf.set_creator("scanner dimostrativo (DEMO)")
    pdf.add_page()
    pdf.image(io.BytesIO(png), x=0, y=0, w=210, h=297)
    return bytes(pdf.output())


def p7m(dati: bytes, firmatario) -> bytes:
    """Busta CAdES (SignedData con il contenuto incluso), DER, firmata con un certificato della CA demo."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7

    cert, chiave = firmatario
    return (pkcs7.PKCS7SignatureBuilder().set_data(dati).add_signer(cert, chiave, hashes.SHA256())
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary]))


def _zip(file: dict[str, bytes | str], *, primo: tuple[str, str] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if primo:
            z.writestr(zipfile.ZipInfo(primo[0]), primo[1])  # «mimetype» di ODT, non compresso
        for nome, dati in file.items():
            z.writestr(nome, dati)
    return out.getvalue()


def docx(titolo: str, paragrafi: list[str], tabella: list[list[str]] | None = None) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    par = lambda t: f'<w:p><w:r><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>'  # noqa: E731
    corpo = par(MARCA) + par(titolo) + "".join(par(p) for p in paragrafi)
    if tabella:
        corpo += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{par(c)}</w:tc>" for c in r) + "</w:tr>"
                                     for r in tabella) + "</w:tbl>"
    return _zip({
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
        'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/'
        'document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
        '2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}"><w:body>{corpo}'
                             "</w:body></w:document>"})


def odt(titolo: str, paragrafi: list[str]) -> bytes:
    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')
    corpo = f"<text:h>{escape(titolo)}</text:h><text:p>{escape(MARCA)}</text:p>" + \
        "".join(f"<text:p>{escape(p)}</text:p>" for p in paragrafi)
    return _zip({
        "META-INF/manifest.xml": '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:'
        'names:tc:opendocument:xmlns:manifest:1.0"><manifest:file-entry manifest:full-path="/" manifest:media-type='
        '"application/vnd.oasis.opendocument.text"/><manifest:file-entry manifest:full-path="content.xml" '
        'manifest:media-type="text/xml"/></manifest:manifest>',
        "content.xml": f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ns}><office:body>'
                       f"<office:text>{corpo}</office:text></office:body></office:document-content>"},
        primo=("mimetype", "application/vnd.oasis.opendocument.text"))


def xlsx(righe: list[list[str]]) -> bytes:
    """Un foglio con celle «inlineStr» (niente sharedStrings)."""
    def col(i):
        return chr(ord("A") + i)
    xml_righe = "".join(
        f'<row r="{r + 1}">' + "".join(f'<c r="{col(c)}{r + 1}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                                       for c, v in enumerate(riga)) + "</row>" for r, riga in enumerate(righe))
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    return _zip({
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
        'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/'
        'workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
        f'package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
                           '<sheet name="Listino DEMO" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
        f'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}"><sheetData>'
                                    f"{xml_righe}</sheetData></worksheet>"})


def zip_file(file: dict[str, bytes]) -> bytes:
    return _zip(file)


def documento_identita() -> bytes:
    """Carta d'identità FAC-SIMILE della legale rappresentante fittizia (JPEG), con la scritta in diagonale."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1000, 640), (236, 242, 250))
    d = ImageDraw.Draw(img)
    f, fb = ImageFont.truetype(str(FONT), 30), ImageFont.truetype(str(FONT_B), 38)
    d.rectangle((14, 14, 986, 626), outline=(40, 70, 120), width=6)
    d.text((40, 30), "REPUBBLICA DEMO — CARTA D'IDENTITÀ FITTIZIA", font=fb, fill=(40, 70, 120))
    d.rectangle((40, 110, 300, 440), outline=(120, 120, 120), width=3, fill=(210, 214, 220))
    d.text((95, 255), "foto assente", font=f, fill=(90, 90, 90))
    for i, riga in enumerate(["Cognome: ESEMPIO", "Nome: GIULIA DEMO", "Nata il: 01/01/1980 a ROMA (RM)",
                              "Codice fiscale: SMPGLD80A41H501X (fittizio)", "Documento n.: CA00000DM",
                              "Scadenza: 31/12/2035", "Rilasciato da: Comune Immaginario"]):
        d.text((330, 120 + i * 46), riga, font=f, fill=(20, 20, 20))
    strato = Image.new("RGBA", (1000, 640), (0, 0, 0, 0))
    ds = ImageDraw.Draw(strato)
    ds.text((150, 230), "FAC-SIMILE", font=ImageFont.truetype(str(FONT_B), 150), fill=(200, 0, 0, 120))
    strato = strato.rotate(18, center=(500, 320))
    img = Image.alpha_composite(img.convert("RGBA"), strato).convert("RGB")
    ImageDraw.Draw(img).text((40, 580), "DOCUMENTO DIMOSTRATIVO — non valido, dati inventati", font=f, fill=(200, 0, 0))
    out = io.BytesIO()
    img.resize((640, 410)).save(out, format="JPEG", quality=60)  # piccola: finisce in ogni PDF di richiesta
    return out.getvalue()


def visura_pdf(denominazione: str, cf: str, rappresentante: str) -> bytes:
    """Visura fittizia con un font di base del PDF (niente TTF incorporato): finisce in ogni PDF di richiesta."""
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_creator("Accesso Civico Online - DEMO")
    pdf.add_page()
    pdf.set_font("helvetica", "B", 9)
    pdf.set_text_color(190, 0, 0)
    pdf.multi_cell(0, 5, MARCA.replace("—", "-"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.set_font("helvetica", "B", 13)
    pdf.multi_cell(0, 8, "Visura dimostrativa del registro delle associazioni", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    for riga in (f"Denominazione: {denominazione}", f"Codice fiscale: {cf} (fittizio)",
                 f"Legale rappresentante: {rappresentante} (persona fittizia)",
                 "Atto inventato per la demo di Accesso Civico Online: non ha alcun valore."):
        pdf.multi_cell(0, 6, riga.replace("—", "-"), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
