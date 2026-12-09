# SPDX-License-Identifier: AGPL-3.0-or-later
"""Analisi delle risposte (05 0.11, 20): estrazione completa del testo, motore «solo LLM», classificazione per
documento, schemi di estrazione, KPI, esportazione. Risposte e documenti sintetici; LLM finto e deterministico
(``tests/llm_finto.py``). Nessuna rete, nessuna PEC reale."""
import base64
import io
import json
import zipfile
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
from django.db import IntegrityError, connection
from fpdf import FPDF

import llm_finto
from aco.api import token as tok
from aco.api import webhook
from aco.cli.principale import main
from aco.core import archivio
from aco.core.models import Evento
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Estrazione, MessaggioPec, Revisione, SchemaEstrazioneVersione, TestoDocumento
from aco.pratiche.servizi import crea_pratica
from aco.risposte import estrai, estrai_testo, interpreta, kpi, pacchetti
from aco.risposte import schema_estrazione as SE
from test_m4 import ORA, _api, _campagna, base  # noqa: F401 (fixture)

RADICE = Path(__file__).resolve().parent.parent
ESEMPI = RADICE / "esempi" / "estrazione"
CIG = ["9A1B2C3D4E", "7C6B5A4D3E"]
VARIABILI = {
    "documenti": ["Contratto con il capitolato o la descrizione del servizio",
                  "Offerta economica aggiudicata o dettaglio delle voci",
                  "Documento che indica prodotto o piattaforma e localizzazione dei dati"],
    "cig": CIG, "contratti": [{"cig": CIG[0], "anno": 2025}, {"cig": CIG[1], "anno": 2024}],
    "ripiego": [{"motivo": "interessi_economici", "serve": ["elenco dei prodotti con quantità e prezzi unitari"]},
                {"motivo": "sicurezza", "serve": ["indicazione del fornitore tecnologico e del paese dei dati"]}],
}


# ---------------------------------------------------------------- documenti sintetici

def pdf_testo(righe: list[str]) -> bytes:
    f = FPDF()
    f.add_page()
    f.set_font("Helvetica", size=10)
    for r in righe:
        f.multi_cell(0, 5, r, new_x="LMARGIN", new_y="NEXT")
    return bytes(f.output())


def pdf_scansionato() -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(img).rectangle((20, 20, 380, 60), outline="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    f = FPDF()
    f.add_page()
    f.image(buf, x=10, y=10, w=180)
    return bytes(f.output())


def p7m(contenuto: bytes, *, pem: bool = False) -> bytes:
    k = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Firmatario di prova")])
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(k.public_key())
            .serial_number(1).not_valid_before(datetime(2026, 1, 1)).not_valid_after(datetime(2030, 1, 1))
            .sign(k, hashes.SHA256()))
    der = pkcs7.PKCS7SignatureBuilder().set_data(contenuto).add_signer(cert, k, hashes.SHA256()).sign(
        serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary])
    return base64.encodebytes(der) if pem else der


def docx(paragrafi: list[str], tabella: list[list[str]] = ()) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    par = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafi)
    tab = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in r) + "</w:tr>"
                  for r in tabella)
    xml = f'<w:document xmlns:w="{w}"><w:body>{par}{"<w:tbl>" + tab + "</w:tbl>" if tab else ""}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def odt(paragrafi: list[str]) -> bytes:
    t = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    o = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    par = "".join(f"<text:p>{p}</text:p>" for p in paragrafi)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", f'<office:document-content xmlns:office="{o}" xmlns:text="{t}"><office:body>'
                                  f"<office:text>{par}</office:text></office:body></office:document-content>")
    return buf.getvalue()


def xlsx(righe: list[list[str]]) -> bytes:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    condivise = [c for r in righe for c in r]
    ss = f'<sst xmlns="{ns}">' + "".join(f"<si><t>{c}</t></si>" for c in condivise) + "</sst>"
    i, rr = 0, []
    for n, r in enumerate(righe, 1):
        celle = []
        for c in r:
            celle.append(f'<c t="s"><v>{i}</v></c>')
            i += 1
        rr.append(f'<row r="{n}">{"".join(celle)}</row>')
    foglio = f'<worksheet xmlns="{ns}"><sheetData>{"".join(rr)}</sheetData></worksheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}"/>')
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", foglio)
    return buf.getvalue()


def zip_di(file: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in file.items():
            z.writestr(nome, dati)
    return buf.getvalue()


def eml(testo: str, allegati: list[tuple[str, bytes]] = ()) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "protocollo@pec.comune0.it", "ricerca@pec.esempio.it", "Re: richiesta"
    m.set_content(testo)
    for nome, dati in allegati:
        if nome.endswith(".eml"):
            from email import message_from_bytes, policy

            m.add_attachment(message_from_bytes(dati, policy=policy.default), filename=nome)
        else:
            m.add_attachment(dati, maintype="application", subtype="octet-stream", filename=nome)
    return m.as_bytes()


RIGA_LISTINO = ("Prodotto piattaforma: Microsoft 365 E3 | Fornitore tecnologico: Microsoft | Modello servizio: SaaS | "
                "Cloud: sì | Importo: 12.500,00 euro")
RIGA_CAPITOLATO = ("Prodotto piattaforma: AWS EC2 | Fornitore tecnologico: AWS | Modello servizio: IaaS | Cloud: sì | "
                   "Region data center: eu-south-1 Milano | Paese dati: Italia")
TESTO_OCR = f"CAPITOLATO TECNICO relativo al CIG {CIG[0]}\nCIG {CIG[0]} | {RIGA_CAPITOLATO}\n"

SCENARI = {
    "protocollo": ("La sua istanza è stata protocollata al n. 4471 del 03/02/2027. Cordiali saluti.", []),
    "diniego": ("Si nega l'accesso ai documenti richiesti ai sensi dell'art. 5-bis, comma 2, lett. c, del d.lgs. "
                "33/2013, a tutela degli interessi economici e commerciali del fornitore.", []),
    "parziale_listino": ("Si trasmette in allegato il listino dei prodotti acquistati. Si nega l'accesso al contratto "
                         "ai sensi dell'art. 5-bis, comma 2, lett. c.",
                         [("listino.xlsx", None)]),
    "capitolato_scansionato": ("Si trasmette in allegato il capitolato tecnico relativo ai contratti richiesti.",
                               [("capitolato.pdf", None)]),
    "p7m_contratto": ("Si trasmette in allegato il contratto firmato digitalmente.", [("contratto.pdf.p7m", None)]),
    "zip": ("Si trasmettono in allegato i documenti richiesti in un archivio compresso.", [("documenti.zip", None)]),
    "chiarimenti": ("Si chiede di precisare la richiesta indicando gli estremi dei contratti di interesse e il periodo.",
                    []),
}


def allegato(nome: str) -> bytes:
    if nome == "listino.xlsx":
        return xlsx([["Listino dei prodotti"], [RIGA_LISTINO]])
    if nome == "capitolato.pdf":
        return pdf_scansionato()
    if nome == "contratto.pdf.p7m":
        return p7m(pdf_testo([f"CONTRATTO di servizi cloud, CIG {CIG[1]}",
                              "Importo: 48.000,00 euro | Durata mesi: 36",
                              "Aggiudicatario: Rivenditore Esempio Srl | Rivenditore o produttore: rivenditore",
                              "Le parti convengono quanto segue." * 3]))
    if nome == "documenti.zip":
        return zip_di({"contratto.docx": docx([f"Contratto CIG {CIG[0]}"], [[RIGA_LISTINO]]),
                       "offerta.odt": odt(["Offerta economica aggiudicata", "Importo: 9.900 euro"]),
                       "determina.txt": "Determina di affidamento n. 12 del 2025. Durata mesi: 24".encode()})
    raise KeyError(nome)


# ---------------------------------------------------------------- impianto

@pytest.fixture
def finto(monkeypatch, settings):
    contatore = llm_finto.installa(monkeypatch, settings)
    monkeypatch.setattr(estrai_testo, "ocr_pdf", lambda dati: TESTO_OCR)
    monkeypatch.setattr(estrai_testo, "ocr_immagine", lambda dati: "testo dell'immagine")
    return contatore


@pytest.fixture
def schemi(db):
    for f in sorted(ESEMPI.glob("*.yaml")):
        SE.importa(f.read_bytes())


def _pratica(b, c, n=0, variabili=VARIABILI):
    e = b.enti[n]
    p = crea_pratica(ente=e, richiedente=b.r, casella=b.cas, campagna=c,
                     template_versione=pdf_mod.template_versione("richiesta_generalizzato"),
                     tipo_accesso="generalizzato", oggetto="Richiesta", variabili=dict(variabili),
                     pec_destinatario=e.pec_istituzionale, motivo_instradamento="x", creata_il=ORA)
    for s in ("approvata", "in_coda", "inviata"):
        tr.transita(p, s, "prova")
    tr.transita(p, "consegnata", "prova", data_consegna=ORA)
    tr.transita(p, "in_attesa_risposta", "prova")
    return p


def _messaggio(p, dati: bytes, giorni: float = 5) -> MessaggioPec:
    b = archivio.salva(dati, tipo_mime="message/rfc822", privato=True)
    m = MessaggioPec.objects.create(pratica=p, casella=p.casella, direzione="entrata", tipo="risposta_ente",
                                    da=p.pec_destinatario, a="ricerca@pec.esempio.it", oggetto="Re: richiesta",
                                    chiave_entrata=f"sha256:{b.sha256}:{p.id}", eml_blob=b, postacert_blob=b,
                                    stato_pec="ricevuto", ricevuto_il=ORA + timedelta(days=giorni))
    tr.transita(p, "da_classificare", "messaggio_ente")
    return m


def _scenario(b, c, nome, n=0, giorni=5):
    testo, allegati = SCENARI[nome]
    p = _pratica(b, c, n)
    m = _messaggio(p, eml(testo, [(a, allegato(a)) for a, _ in allegati]), giorni)
    return p, m, interpreta.interpreta(m)


# ---------------------------------------------------------------- estrazione del testo (05 § 9, ANR-R01..R06)

def test_estrazione_completa_formati_annidati(monkeypatch):
    monkeypatch.setattr(estrai_testo, "ocr_immagine", lambda dati: "TESTO OCR DELL'IMMAGINE")
    interno = eml("Messaggio inoltrato con nota.", [("nota.txt", b"Nota interna: Durata mesi: 12")])
    dati = eml("Si trasmettono i documenti.", [
        ("contratto.pdf", pdf_testo(["Contratto di prova " * 10])),
        ("contratto2.pdf.p7m", p7m(pdf_testo(["Contratto firmato " * 10]))),
        ("relazione.docx.p7m", p7m(docx(["Relazione firmata"], [["Voce", "Importo"]]), pem=True)),
        ("pacchetto.zip", zip_di({"a/offerta.odt": odt(["Offerta in ODT"]), "listino.xlsx": xlsx([["X", "Y"]]),
                                  "inoltro.eml": interno})),
        ("foto.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40),
        ("daticert.xml", b"<postacert/>"),
        ("ignoto.bin", b"\x00\x01\x02"),
    ])
    docs = estrai_testo.documenti(dati)
    per = {d.percorso: d for d in docs}
    assert "daticert.xml" not in per  # la busta PEC non è un documento
    assert per["corpo"].testo.startswith("Si trasmettono") and per["corpo"].livello == 0
    assert (per["contratto.pdf"].metodo, per["contratto.pdf"].esito) == ("pdf", "ok")
    assert per["contratto2.pdf.p7m"].contenitore and "Contratto firmato" in per["contratto2.pdf.p7m/contratto2.pdf"].testo
    assert per["contratto2.pdf.p7m/contratto2.pdf"].livello == 2
    assert "Voce | Importo" in per["relazione.docx.p7m/relazione.docx"].testo  # p7m in base64, docx con tabella
    assert per["pacchetto.zip/a/offerta.odt"].testo == "Offerta in ODT"
    assert per["pacchetto.zip/listino.xlsx"].metodo == "xlsx" and "X | Y" in per["pacchetto.zip/listino.xlsx"].testo
    assert "Durata mesi: 12" in per["pacchetto.zip/inoltro.eml/nota.txt"].testo
    assert per["pacchetto.zip/inoltro.eml/nota.txt"].livello == 3
    assert (per["foto.png"].metodo, per["foto.png"].testo) == ("ocr", "TESTO OCR DELL'IMMAGINE")
    assert per["ignoto.bin"].esito == "non_supportato"
    testo = estrai_testo.componi(docs)
    assert "=== DOCUMENTO D1: contratto.pdf (sha256" in testo and "metodo: pdf" in testo  # LLM-R83


def test_limiti_degli_archivi(monkeypatch):
    troppi = zip_di({f"f{i}.txt": b"x" for i in range(estrai_testo.MAX_FILE_ZIP + 1)})
    fuga = zip_di({"../fuori.txt": b"x"})
    monkeypatch.setattr(estrai_testo, "MAX_BYTE_ZIP", 1000)
    bomba = zip_di({"grande.txt": b"0" * 5000})  # dichiara poco, si ferma al contatore
    profondo = zip_di({"l2.zip": zip_di({"l3.zip": zip_di({"l4.txt": b"troppo in fondo"})})})
    docs = {d.percorso: d for d in estrai_testo.documenti(eml("Archivi.", [
        ("troppi.zip", troppi), ("fuga.zip", fuga), ("bomba.zip", bomba), ("profondo.zip", profondo)]))}
    assert docs["troppi.zip"].esito == "troppi_file" and not any(k.startswith("troppi.zip/") for k in docs)
    assert docs["fuga.zip"].esito == "percorso_non_ammesso"
    assert docs["bomba.zip"].esito == "troppo_grande"
    assert docs["profondo.zip/l2.zip/l3.zip/l4.txt"].esito == "profondita"  # quarto livello rifiutato


def test_documenti_registrati_con_sha256_e_riletti_senza_ricalcolo(base, finto, monkeypatch):
    c = _campagna(base, codice="prova-testi")
    p = _pratica(base, c)
    m = _messaggio(p, eml("Si trasmette il contratto in allegato, come richiesto.",
                          [("contratto.pdf.p7m", allegato("contratto.pdf.p7m"))]))
    from aco.risposte import documenti

    docs = documenti.del_messaggio(m)
    righe = list(TestoDocumento.objects.filter(messaggio=m).order_by("numero"))
    assert [r.percorso for r in righe] == ["corpo", "contratto.pdf.p7m", "contratto.pdf.p7m/contratto.pdf"]
    assert righe[2].metodo == "pdf" and righe[2].caratteri > 50 and righe[2].blob_id == docs[2].sha256
    assert "CONTRATTO" in archivio.leggi(righe[2].testo_blob_id).decode()
    monkeypatch.setattr(estrai_testo, "documenti", lambda dati: pytest.fail("non deve ricalcolare"))
    assert [d.testo for d in documenti.del_messaggio(m)] == [d.testo for d in docs]


def test_pdf_scansionato_senza_ocr_testo_insufficiente(base, finto, monkeypatch):
    monkeypatch.setattr(estrai_testo, "ocr_pdf", lambda dati: None)
    c = _campagna(base, codice="ict-d-ocr")
    p, m, i = _scenario(base, c, "capitolato_scansionato")
    d = TestoDocumento.objects.get(messaggio=m, percorso="capitolato.pdf")
    assert d.esito == "ocr_non_disponibile"
    r = Revisione.objects.get(messaggio=m)
    assert "testo_insufficiente" in r.motivo and not i.applicata
    solo_scan = _messaggio(_pratica(base, c, 1), eml("Allegato.", [("scan.pdf", pdf_scansionato())]))
    assert interpreta.interpreta(solo_scan) is None
    assert Revisione.objects.get(messaggio=solo_scan).motivo.startswith("testo_insufficiente")


# ---------------------------------------------------------------- motore «solo LLM» e documenti (LLM-R36b, ANR-R07)

def test_scenari_con_llm_finto(base, finto, schemi):
    c = _campagna(base, codice="ict-d-prova-g1")
    esiti = {nome: _scenario(base, c, nome, n) for n, nome in enumerate(["protocollo", "diniego", "parziale_listino",
                                                                         "capitolato_scansionato", "p7m_contratto", "zip"])}
    # ricevuta di protocollo: decide l'LLM, automatica sopra soglia; il segnale delle regole resta registrato
    p, m, i = esiti["protocollo"]
    p.refresh_from_db()
    assert (i.tipo, i.applicata, p.stato) == ("ricevuta_protocollo", True, "in_attesa_risposta")
    assert i.chiamata.fornitore == "llm" and i.dati["segnale_regole"]["tipo"] == "ricevuta_protocollo"
    assert i.chiamata.versione_istruzioni.startswith("interpreta-v003@")
    # diniego per interessi economici: in revisione, motivo riconosciuto
    p, m, i = esiti["diniego"]
    assert (i.tipo, i.dati["motivi_diniego"], i.applicata) == ("diniego", ["5bis_c2_c"], False)
    # parziale con listino: il listino soddisfa il ripiego per interessi economici
    p, m, i = esiti["parziale_listino"]
    assert i.tipo == "diniego_parziale"
    (d,) = i.dati["documenti_ricevuti"]
    assert (d["che_documento"], d["soddisfa"], d["voce_ripiego"]) == (
        "listino", "ripiego", "elenco dei prodotti con quantità e prezzi unitari")
    x = Estrazione.objects.get(messaggio=m)
    v = {a["campo"]: a for a in x.dati["valori"]}
    assert v["fornitore_tecnologico"]["valore"] == "microsoft" and v["importo"]["valore"] == 12500.0
    assert v["fornitore_tecnologico"]["consumatore"] == {"campo": "imbuto.giurisdizione", "asse": "giurisdizione",
                                                         "valore": "EXTRA-UE"}
    assert v["cloud"]["valore"] is True and v["cloud"]["consumatore"]["valore"] == "incluso-certo"
    # capitolato scansionato: OCR, CIG riconosciuto, sinonimo AWS -> amazon
    p, m, i = esiti["capitolato_scansionato"]
    assert TestoDocumento.objects.get(messaggio=m, percorso="capitolato.pdf").metodo == "ocr"
    (d,) = i.dati["documenti_ricevuti"]
    assert (d["che_documento"], d["soddisfa"], d["cig"]) == ("capitolato", "richiesta", [CIG[0]])
    v = {a["campo"]: a for a in Estrazione.objects.get(messaggio=m).dati["valori"]}
    assert v["fornitore_tecnologico"]["valore"] == "amazon" and v["paese_dati"]["valore"] == "IT"
    assert v["prodotto_piattaforma"]["cig"] == CIG[0] and v["modello_servizio"]["consumatore"]["valore"] == "incluso-certo"
    # p7m con contratto: importo e durata normalizzati, canale «rivenditore»
    p, m, i = esiti["p7m_contratto"]
    v = {a["campo"]: a for a in Estrazione.objects.get(messaggio=m).dati["valori"]}
    assert (v["importo"]["valore"], v["durata_mesi"]["valore"], v["rivenditore_o_produttore"]["valore"]) == (
        48000.0, 36.0, "rivenditore")
    # zip con più file: un'estrazione per documento con testo
    p, m, i = esiti["zip"]
    nomi = sorted(x.dati["documento_nome"] for x in Estrazione.objects.filter(messaggio=m))
    assert nomi == ["contratto.docx", "determina.txt", "offerta.odt"]
    assert {d["che_documento"] for d in i.dati["documenti_ricevuti"]} == {"contratto", "offerta_economica", "determina"}
    assert Evento.objects.filter(tipo="estrazione.completata").count() == Estrazione.objects.count()


def test_chiarimenti_e_motore_regole(base, finto, schemi, monkeypatch, settings):
    c = _campagna(base, codice="ict-d-chiar")
    p, m, i = _scenario(base, c, "chiarimenti")
    assert i.tipo == "chiarimenti" and not i.applicata and not Estrazione.objects.filter(messaggio=m).exists()
    monkeypatch.setattr(settings.CONF, "interpretazione_motore", "regole")
    prima = finto["chiamate"]
    p, m, i = _scenario(base, c, "protocollo", n=1)
    assert finto["chiamate"] == prima and i.chiamata.fornitore == "regole" and i.applicata  # le regole decidono


def test_cache_registro_e_costo(base, finto, schemi):
    c = _campagna(base, codice="ict-d-cache")
    p1, m1, i1 = _scenario(base, c, "diniego", n=0)
    n = finto["chiamate"]
    p2, m2, i2 = _scenario(base, c, "diniego", n=1)  # stesso testo: stessa chiave, nessuna chiamata nuova
    assert finto["chiamate"] == n and i2.chiamata_id == i1.chiamata_id
    ch = i1.chiamata
    assert ch.chiave_cache and ch.costo_eur > 0 and ch.token_input > 0 and ch.esito == "ok"
    assert b"<<<MESSAGGIO" in archivio.leggi(ch.input_blob_id)


def test_documento_inesistente_o_cig_estraneo_tolto(base, finto, schemi):
    c = _campagna(base, codice="ict-d-errori")
    p = _pratica(base, c)
    m = _messaggio(p, eml("Si trasmette il contratto.", [("contratto.pdf", pdf_testo(["Contratto " * 20]))]))
    from aco.risposte import registro

    ctx = registro.contesto_di(m)
    dati = {"tipo": "documenti", "motivi_diniego": [], "citazioni": [], "sintesi": "x", "confidenza": 0.9,
            "documenti_ricevuti": [
                {"documento": "D7", "che_documento": "contratto", "soddisfa": "richiesta"},
                {"documento": "D1", "che_documento": "contratto", "soddisfa": "richiesta", "cig": ["ZZZZZZZZZZ"]},
                {"documento": "D1", "che_documento": "contratto", "soddisfa": "ripiego", "voce_ripiego": "inventata"},
                {"documento": "D1", "che_documento": "contratto", "soddisfa": "richiesta", "voci_richieste": [1]}]}
    d, errori = registro.valida(dati, registro.input_di(m)[0], ctx)
    assert len(d["documenti_ricevuti"]) == 1 and d["confidenza"] == 0
    assert all(e.startswith("documento") for e in errori) and len(errori) == 3


def test_estrazione_con_citazione_inventata(base, finto, schemi):
    c = _campagna(base, codice="ict-d-inventa")
    p = _pratica(base, c)
    m = _messaggio(p, eml("Si trasmette il contratto richiesto in allegato.",
                          [("contratto.pdf", pdf_testo([f"Contratto CIG {CIG[0]}", RIGA_LISTINO, "INVENTA"]))]))
    interpreta.interpreta(m)
    x = Estrazione.objects.get(messaggio=m)
    cattivi = [v for v in x.dati["valori"] if not v["valido"]]
    assert len(cattivi) == 1 and cattivi[0]["confidenza"] == 0 and "citazione assente" in cattivi[0]["errori"][0]
    assert x.confidenza == 0.9  # minima fra i valori validi


def test_decisione_umana_su_estrazione(base, finto, schemi):
    c = _campagna(base, codice="ict-d-decide")
    p, m, i = _scenario(base, c, "p7m_contratto")
    x = Estrazione.objects.get(messaggio=m)
    n = estrai.decidi(x, base.u, "correggi", valori=[{"campo": "importo", "valore": "50.000 euro"}], nota="dal PDF")
    assert (n.stato, n.dati["valori"][0]["valore"], n.dati["proposta_id"]) == ("corretta", 50000.0, x.id)
    with pytest.raises(ValueError):
        estrai.decidi(x, base.u, "correggi", valori=[{"campo": "importo", "valore": "molti"}])
    assert [r["stato"] for r in estrai.esporta_campagna(c)] == ["corretta"]  # la decisione supera la proposta


# ---------------------------------------------------------------- schemi di estrazione (ANR-R10..R13)

def test_schemi_versioni_e_risoluzione(db, base):
    esiti = [SE.importa(f.read_bytes()) for f in sorted(ESEMPI.glob("*.yaml"))]
    assert [e[0]["versione"] for e in esiti] == [1] * 5
    assert SE.importa((ESEMPI / "cmp-ict-c.yaml").read_bytes())[0]["nuova_versione"] is False
    d = yaml.safe_load((ESEMPI / "cmp-ict-c.yaml").read_text(encoding="utf-8"))
    d["soglia_confidenza"] = 0.9
    assert SE.importa(json.dumps(d))[0]["versione"] == 2
    v = SE.trova("cmp-ict-c@1")
    with pytest.raises(IntegrityError), connection.cursor() as cur:
        cur.execute("UPDATE schema_estrazione_versione SET sha256 = 'x' WHERE id = %s", [v.id])
    assert SE.per_campagna(_campagna(base, codice="ict-c-c1-g1")).codice == "cmp-ict-c"
    assert SE.per_campagna(_campagna(base, codice="ict-e-e1-g1")).codice == "cmp-ict-e"
    assert SE.per_campagna(_campagna(base, codice="altra-campagna")) is None


@pytest.mark.parametrize("modifica, messaggio", [
    (lambda d: d["campi"].append({"nome": "x_enum", "descrizione": "senza valori", "tipo": "enum"}), "valori"),
    (lambda d: d["domande"][0]["campi"].append("inesistente"), "non dichiarati"),
    (lambda d: d["kpi"].append({"codice": "quota_x", "nome": "q", "misura": "quota"}), "numeratore"),
    (lambda d: d.update(applica_a={}), "applica_a"),
    (lambda d: d["campi"][0].update(tipo="colore"), "tipo"),
])
def test_schemi_non_validi(db, modifica, messaggio):
    d = yaml.safe_load((ESEMPI / "cmp-ict-d.yaml").read_text(encoding="utf-8"))
    modifica(d)
    with pytest.raises(SE.SchemaNonValido, match=messaggio):
        SE.importa(json.dumps(d))
    assert not SchemaEstrazioneVersione.objects.exists()


@pytest.mark.parametrize("campo, grezzo, atteso", [
    ({"tipo": "importo_eur"}, "€ 1.234,56", 1234.56), ({"tipo": "importo_eur"}, "12 mila euro", 12000.0),
    ({"tipo": "numero"}, "1.500", 1500.0), ({"tipo": "numero"}, "0,05", 0.05), ({"tipo": "data"}, "03/02/2027", "2027-02-03"),
    ({"tipo": "data"}, "3 febbraio 2027", "2027-02-03"), ({"tipo": "booleano"}, "Sì", True),
    ({"tipo": "enum", "valori": ["amazon"], "sinonimi": {"AWS": "amazon"}}, "aws", "amazon"),
    ({"tipo": "paese"}, "Irlanda", "IE"), ({"tipo": "cig"}, "9a1b2c3d4e", "9A1B2C3D4E"),
    ({"tipo": "elenco"}, "allegato A; allegato B", ["allegato A", "allegato B"]),
])
def test_normalizzazione_dei_valori(campo, grezzo, atteso):
    assert SE.normalizza_valore(campo, grezzo) == atteso


@pytest.mark.parametrize("campo, grezzo", [
    ({"tipo": "numero", "validazione": {"max": 10}}, "11"), ({"tipo": "data"}, "31/02/2027"),
    ({"tipo": "enum", "valori": ["a"]}, "b"), ({"tipo": "cig"}, "123"), ({"tipo": "booleano"}, "forse"),
])
def test_valori_non_validi(campo, grezzo):
    with pytest.raises(ValueError):
        SE.normalizza_valore(campo, grezzo)


def test_pacchetti_completi_e_registrati():
    registro = (pacchetti.RADICE / "REGISTRO.md").read_text(encoding="utf-8")
    for compito, versione in pacchetti.ATTIVI.items():
        p = pacchetti.carica(compito, versione)
        assert p.esempi and all(e["sintetico"] is True for e in p.esempi)
        assert p.parametri["temperatura"] == 0 and len(p.sha256) == 64
        assert f"| {compito} | {versione} |" in registro


# ---------------------------------------------------------------- KPI ed esportazione (ANR-R30..R41)

def test_kpi_api_export_webhook(base, finto, schemi):
    c = _campagna(base, codice="ict-d-kpi-g1")
    giorni = {"protocollo": 2, "diniego": 10, "parziale_listino": 20, "capitolato_scansionato": 40, "zip": 3}
    for n, (nome, g) in enumerate(giorni.items()):
        _scenario(base, c, nome, n, giorni=g)
    d = kpi.kpi_campagna(c, ora=ORA + timedelta(days=60))
    k = {x["codice"]: x for x in d["kpi"]}
    assert d["schema"] == "cmp-ict-d" and len(k) == 10
    (t,) = k["tasso_risposta_30g"]["valori"]
    assert (t["gruppo"], t["valore"], t["n"]) == ({"campagna": c.codice, "categoria_ente": "L6"}, 80.0, 5)
    assert k["tempo_mediano_risposta"]["valori"][0]["valore"] == 10.0
    # i motivi contano solo dalle interpretazioni applicate (confermate da una persona): qui sono ancora proposte
    assert k["quota_dinieghi_per_motivo"]["valori"] == []
    assert k["campi_sopra_soglia"]["valori"] and all(v["valore"] == 100.0 for v in k["campi_sopra_soglia"]["valori"])
    assert k["euro_incerto_risolti"]["calcolato_da"] == "consumatore" and k["euro_incerto_risolti"]["valori"] == []
    assert k["costo_llm_per_risposta"]["valori"][0]["valore"] > 0
    assert "tasso_risposta_30g" in kpi.csv_kpi(d)
    t = tok.crea(base.u, "prova")
    r = _api("get", f"/campagne/{c.codice}/kpi", t)
    assert r.status_code == 200 and r.json()["schema"] == "cmp-ict-d"
    assert _api("get", f"/campagne/{c.codice}/kpi?formato=csv", t)["Content-Type"].startswith("text/csv")
    e = _api("get", f"/campagne/{c.codice}/estrazioni", t).json()
    assert e["formato"] == "aco.estrazione-export/1" and e["estrazioni"][0]["schema_sha256"]
    assert e["estrazioni"][0]["contratti"] == [{"cig": CIG[0], "anno": 2025}, {"cig": CIG[1], "anno": 2024}]
    assert _api("get", f"/campagne/{c.codice}/estrazioni?dopo={e['ultimo_id']}", t).json()["estrazioni"] == []
    righe_csv = _api("get", f"/campagne/{c.codice}/estrazioni?formato=csv", t).content.decode().splitlines()
    assert righe_csv[0].startswith("estrazione,stato,schema") and len(righe_csv) > 5
    x = e["estrazioni"][0]["id"]
    r = _api("post", f"/estrazioni/{x}/decisione", t, data={"azione": "scarta"}, content_type="application/json")
    assert r.status_code == 200 and r.json()["stato"] == "scartata"
    assert _api("post", f"/estrazioni/{x}/decisione", t, data={"azione": "boh"},
                content_type="application/json").status_code == 422
    assert _api("get", "/schemi-estrazione", t).json()[0]["codice"] == "cmp-ict-a"
    assert b"codice: cmp-ict-c" in _api("get", "/schemi-estrazione/cmp-ict-c?formato=yaml", t).content
    ev = Evento.objects.filter(tipo="estrazione.completata").last()
    assert webhook.nome_pubblico(ev) == "estrazione.completata"
    corpo = json.loads(webhook.corpo(ev, "estrazione.completata", c.codice))
    assert set(corpo["dati"]) <= webhook.CAMPI_DATI and "valori" not in corpo["dati"]
    # pubblico: solo per campagne pubbliche e solo i KPI pubblici
    assert _api("get", f"/pub/campagne/{c.codice}/kpi").status_code == 404
    type(c).objects.filter(id=c.id).update(pubblica=True, stato="in_invio")
    pub = _api("get", f"/pub/campagne/{c.codice}/kpi").json()
    assert "costo_llm_per_risposta" not in {x["codice"] for x in pub["kpi"]}


def test_cli_estrazione(base, finto, schemi, capsys):
    assert main(["estrazione", "importa", str(ESEMPI / "cmp-ict-a.yaml")]) == 0
    assert '"nuova_versione": false' in capsys.readouterr().out
    assert main(["estrazione", "elenco"]) == 0 and "cmp-ict-e" in capsys.readouterr().out
    c = _campagna(base, codice="ict-d-cli")
    _scenario(base, c, "p7m_contratto")
    capsys.readouterr()
    assert main(["estrazione", "kpi", c.codice, "--formato", "csv"]) == 0
    assert "documenti_ottenuti_su_richiesti" in capsys.readouterr().out
    assert main(["estrazione", "esporta", c.codice, "--formato", "csv"]) == 0
    assert "contratto.importo" in capsys.readouterr().out
    assert main(["estrazione", "estrai"]) == 0 and '"estrazioni_nuove": 0' in capsys.readouterr().out
    x = Estrazione.objects.first()
    assert main(["estrazione", "decidi", str(x.id), "conferma"]) == 0 and "confermata" in capsys.readouterr().out


def test_web_sezione_analisi(base, finto, schemi):
    from test_web import _entra

    c = _campagna(base, codice="ict-d-web")
    _scenario(base, c, "zip")
    client = _entra(base.u)
    r = client.get(f"/io/campagne/{c.codice}/")
    assert r.status_code == 200 and "Analisi delle risposte" in r.content.decode() and "cmp-ict-d" in r.content.decode()
    r = client.get(f"/io/campagne/{c.codice}/analisi-estrazioni.csv")
    assert r.status_code == 200 and "attachment" in r["Content-Disposition"]
    assert client.get(f"/io/campagne/{c.codice}/analisi-altro.csv").status_code == 404
