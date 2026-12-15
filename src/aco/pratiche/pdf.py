# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF unico (10 § 4, 14 § 3.5): testo da template Jinja2 versionati, impaginazione fpdf2,
allegati (documento d'identità, delega) uniti con pypdf, riquadro firma con l'immagine.

Codice di colla: Jinja2 compone il testo, fpdf2 impagina (markdown semplice: **grassetto**),
pypdf unisce le parti. Il PDF generato si archivia come blob privato; l'anteprima è lo
stesso file che parte (PDF-R02).
"""
import hashlib
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import transaction
from fpdf import FPDF
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pypdf import PdfReader, PdfWriter

from aco import firme
from aco.campagne import categorie
from aco.core import archivio, eventi
from aco.pratiche import ragionevolezza
from aco.pratiche.models import DocumentoRichiedente, Rappresentanza, Template, TemplateVersione

MODELLI = Path(__file__).parent / "modelli"
# Indirizzo pubblico del sito del progetto, citato nelle richieste (v6: politica di invio). Unico punto da cambiare
# quando arriva il dominio definitivo (STATE.md, «Indirizzo definitivo»).
SITO = "https://accessociviconline.it"
VERSIONI = {  # tipo di template -> versione corrente del file in modelli/ (TPL-R01: mai modificare, aggiungere)
    # v4: v3 + blocco facoltativo «Ambito di applicazione» quando l'ente ha un record di ambito soggettivo con titoli
    # (18 AMB-R10); v3: v2 + elenco dei contratti (CIG) per i quali si chiedono gli stessi tipi di documento (17 CAT-R23, 04
    # CAM-R04b); v2: modello di richiesta 0.2 (CAT-R20); v1 e v2 restano per le pratiche già create
    # v5 (D-27, 2/12/2026): frase esplicita «Domicilio digitale per ogni comunicazione relativa alla presente istanza:
    # {pec_ricezione}», la casella di ricezione separata da quella di invio (04 CAM-R03c); v4 resta per le pratiche già create
    # v6 (14/12/2026, decisione di Fabio, analisi legale 0.6 § 2.1): v5 + «Richiesta determinata e non onerosa» (numero
    # massimo di documenti, nessuna elaborazione, reperimento dal protocollo, documenti spesso già pubblici, intervallo
    # minimo fra le richieste all'ente) e Ad. Plen. 10/2020 per i contratti; v5 resta per le pratiche già create
    # v7 (15/12/2026, richiesta di Fabio, #33, 17 CAT-R25): il paragrafo risponde voce per voce alle tre causali di
    # rigetto («Non è massiva», «Non è onerosa», «Non richiede elaborazione»); v6 resta per le pratiche già create
    "richiesta_generalizzato": 7,
    "richiesta_semplice": 2, "sollecito": 1, "riesame": 1,
    "istanza_potere_sostitutivo": 1,
}
DOCUMENTI_IDENTITA = ("carta_identita", "passaporto", "patente")
FONT_TESTO = firme.CARTELLA_FONT / "TitilliumWeb-Regular.ttf"
FONT_GRASSETTO = firme.CARTELLA_FONT / "TitilliumWeb-Bold.ttf"
_env = Environment(loader=FileSystemLoader(MODELLI), undefined=StrictUndefined, keep_trailing_newline=True,
                   trim_blocks=False, autoescape=False)


class ViaNonValida(Exception):
    """14 FIR-R17 / 02 PEC-R08: casella non domicilio digitale senza firma e documento valido."""


@dataclass
class Via:
    firmatario: object                  # persona fisica che sottoscrive
    rappresentato: object | None        # persona giuridica, se c'è
    firma: object | None
    documento: object | None            # DocumentoRichiedente da allegare (art. 65 CAD)
    delega: object | None               # blob della delega o visura
    regola: str
    rapporto: str | None = None         # rapporto con la persona giuridica (RAP-R01), se c'è
    avvisi: list = field(default_factory=list)


# ---------------------------------------------------------------- template versionati

SCHEMA_VARIABILI = {
    1: {"documenti": "lista", "periodo": "testo", "finalita": "testo", "ufficio": "testo"},
    2: {"documenti": "lista", "periodo": "testo", "finalita": "testo", "ufficio": "testo", "riferimento": "testo",
        "documenti_esclusi": "lista", "ripiego": "lista di {motivo, base, serve, rinuncia} (17 § 3)",
        "categoria": "{codice, versione, sha256, nome}"},
    3: {"documenti": "lista di tipi di documento (≤ 5, CAM-R04)", "periodo": "testo", "finalita": "testo",
        "ufficio": "testo", "riferimento": "testo", "cig": "lista (≤ 10, CAM-R04b)",
        "contratti": "lista di {cig, oggetto, anno} (17 CAT-R23)", "documenti_esclusi": "lista",
        "ripiego": "lista di {motivo, base, serve, rinuncia} (17 § 3)", "categoria": "{codice, versione, sha256, nome}"},
    4: {"documenti": "lista di tipi di documento (≤ 5, CAM-R04)", "periodo": "testo", "finalita": "testo",
        "ufficio": "testo", "riferimento": "testo", "cig": "lista (≤ 10, CAM-R04b)",
        "contratti": "lista di {cig, oggetto, anno} (17 CAT-R23)", "documenti_esclusi": "lista",
        "ripiego": "lista di {motivo, base, serve, rinuncia} (17 § 3)", "categoria": "{codice, versione, sha256, nome}",
        "ambito_categoria": "testo (18 AMB-R10)", "ambito_controllo": "testo",
        "ambito_titoli": "lista di {isin, data_emissione, mercato, scadenza, data_rimborso, fonte}",
        "ambito_analisi_url": "URL", "ambito_conclusione": "testo; senza titoli o conclusione il blocco non compare"},
}
# v5 (D-27): le variabili della v4; il domicilio per le risposte {pec_ricezione} viene dalla casella di ricezione
SCHEMA_VARIABILI[5] = {**SCHEMA_VARIABILI[4], "pec_ricezione": "dalla casella di ricezione (04 CAM-R03c), non dalla riga"}
# v6: le variabili della v5; {giorni_fra_richieste} è il limite per ente dell'istanza (04 LIM-01), non della riga
SCHEMA_VARIABILI[6] = {**SCHEMA_VARIABILI[5], "giorni_fra_richieste": "limite per ente dell'istanza (04 LIM-01), non dalla riga"}
# v7: le variabili della v6; {elenchi} viene dai documenti (17 CAT-R25), non dalla riga
SCHEMA_VARIABILI[7] = {**SCHEMA_VARIABILI[6], "elenchi": "vero se un documento nomina un elenco o un prospetto (17 CAT-R25)"}


def template_versione(tipo: str, versione: int | None = None) -> TemplateVersione:
    """Registra in ``template_versione`` il file del pacchetto (corpo come blob), approvato come base.
    Senza ``versione`` è quella corrente di ``VERSIONI``; le precedenti restano per le pratiche già create."""
    n = versione or VERSIONI[tipo]
    corpo = (MODELLI / f"{tipo}-v{n}.j2").read_bytes() + b"\n" + (MODELLI / "_intestazione.j2").read_bytes()
    t, _ = Template.objects.get_or_create(codice=f"base-{tipo}", defaults={"tipo": tipo})
    tv = TemplateVersione.objects.filter(template=t, versione=n).first()
    if tv is None:
        blob = archivio.salva(corpo, tipo_mime="text/plain", nome_origine=f"{tipo}-v{n}.j2")
        schema = SCHEMA_VARIABILI.get(n if tipo == "richiesta_generalizzato" else 1, SCHEMA_VARIABILI[1])
        tv = TemplateVersione.objects.create(template=t, versione=n, corpo_blob=blob, schema_variabili=schema,
                                             approvato_il=datetime.now(timezone.utc))
    elif tv.corpo_blob_id != hashlib.sha256(corpo).hexdigest():
        raise RuntimeError(f"il modello {tipo}-v{n} è cambiato senza nuova versione (TPL-R01)")
    return tv


# ---------------------------------------------------------------- via di invio (FIR-R17)

def via(pratica, oggi: date | None = None) -> Via:
    oggi = oggi or date.today()
    r = pratica.richiedente
    rappresentato, delega, rapporto = None, None, None
    if r.tipo == "persona_giuridica":
        rap = (Rappresentanza.objects.filter(persona_giuridica=r, valido_dal__lte=oggi)
               .exclude(valido_al__lt=oggi).select_related("persona_fisica").first())
        if rap is None:
            raise ViaNonValida("persona giuridica senza persona fisica collegata (RAP-R04)")
        rappresentato, r, delega, rapporto = r, rap.persona_fisica, rap.documento_blob, rap.rapporto
    firma = firme.attiva(r)
    doc = (DocumentoRichiedente.objects.filter(richiedente=r, tipo__in=DOCUMENTI_IDENTITA)
           .exclude(scade_il__lt=oggi).order_by("-caricato_il").first())
    if pratica.casella.e_domicilio_digitale:
        return Via(r, rappresentato, firma, None, delega, "c-bis: domicilio digitale", rapporto=rapporto)
    if firma and doc:
        return Via(r, rappresentato, firma, doc, delega, "c: firma in immagine e documento d'identità",
                   rapporto=rapporto)
    manca = " e ".join(x for x, ok in (("firma", firma), ("documento d'identità valido", doc)) if not ok)
    raise ViaNonValida(f"via_non_valida: casella non domicilio digitale, manca {manca} (14 FIR-R17)")


# ---------------------------------------------------------------- testo

def _persona(r) -> dict:
    d = r.dati_personali or {}
    return {"nome_completo": r.denominazione, "codice_fiscale": r.codice_fiscale,
            "luogo_nascita": d.get("luogo_nascita"), "data_nascita": d.get("data_nascita"),
            "residenza": d.get("residenza"), "sede": d.get("sede") or d.get("residenza"), "luogo": d.get("luogo")}


def contesto(pratica, v: Via, **extra) -> dict:
    r = _persona(v.firmatario)
    if v.rappresentato is not None:
        r["ente_rappresentato"] = {**_persona(v.rappresentato), "denominazione": v.rappresentato.denominazione}
        # RAP-R01: la frase viene dal rapporto registrato (il legale rappresentante allega la visura, che non
        # lo rende un delegato); socio e dipendente agiscono come delegati
        r["rapporto"] = "legale rappresentante" if v.rapporto == "legale_rappresentante" else "delegato"
    else:
        r["ente_rappresentato"] = None
    var = {"documenti": [], "contratti": [], "cig": [], "periodo": None, "finalita": None, "ufficio": None, "norma": None,
           "argomenti": None, "data_diniego": None, "descrizione_diniego": None, "riferimento": None,
           **(pratica.variabili or {})}
    for k in ("argomenti", "data_diniego", "descrizione_diniego"):  # dati del seguito (riesame), non della pratica
        if extra.get(k) is not None:
            var[k] = extra.pop(k)
    var["documenti_esclusi"] = categorie.lista(var.get("documenti_esclusi"))  # 17 CAT-R12
    if "ambito_titoli" not in var:  # 18 AMB-R10: blocco «Ambito di applicazione» dal record dell'ente, se ha titoli
        from aco.enti import ambito

        var.update(ambito.variabili_richiesta(ambito.per_ente(getattr(pratica.ente, "codice_fiscale", None)))
                   or {"ambito_titoli": [], "ambito_conclusione": None})
    var["ripiego_voci"] = categorie.ripiego_per_testo(categorie.ripiego_di(var))
    ricezione = casella_ricezione_di(pratica)
    # «casella» nei modelli è il domicilio digitale per le risposte (04 CAM-R03c): la casella di ricezione se c'è
    from aco.campagne.servizi import limiti_istanza

    # v6: intervallo minimo garantito fra due richieste allo stesso ente su tutta la piattaforma (04 LIM-01): quello
    # dell'istanza, perché una campagna può solo stringerlo e le altre campagne usano almeno questo
    giorni = limiti_istanza()["giorni_fra_richieste_per_ente"]
    return {"codice": pratica.codice, "ente": pratica.ente, "pec": extra.pop("pec", pratica.pec_destinatario),
            "casella": ricezione, "pec_ricezione": ricezione.indirizzo, "giorni_fra_richieste": giorni,
            "elenchi": ragionevolezza.nomina_elenchi(var), "sito": SITO, "r": r, "v": var, "g0": None, "s1": None,
            "motivo": None, **extra}


def casella_ricezione_di(pratica):
    """Casella di ricezione della pratica, anche per le pratiche finte della prova a secco (``campagna`` facoltativa)."""
    from aco.pec import pool

    c = getattr(pratica, "campagna", None)
    if c is not None and c.casella_ricezione_id:
        return c.casella_ricezione
    richiedente_id = getattr(pratica, "richiedente_id", None) or pratica.casella.richiedente_id
    return pool.casella_ricezione_istanza(richiedente_id) or pratica.casella


def rendi(tipo: str, ctx: dict, versione: int | None = None) -> str:
    return _env.get_template(f"{tipo}-v{versione or VERSIONI[tipo]}.j2").render(**ctx).strip() + "\n"


def versione_della_pratica(pratica, tipo: str) -> TemplateVersione:
    """La richiesta si rigenera sempre con la versione del modello legata alla pratica (TPL-R01): una pratica
    nata con la v1 resta v1 anche dopo l'arrivo della v2. I seguiti usano la versione corrente del loro tipo."""
    tv = getattr(pratica, "template_versione", None)
    if tv is not None and tv.template.tipo == tipo:
        return template_versione(tipo, tv.versione)
    return template_versione(tipo)


# ---------------------------------------------------------------- impaginazione

class _Pdf(FPDF):
    piede = ""

    def header(self):
        if getattr(settings.CONF, "demo", False):  # 16 DEMO-R07: ogni PDF dell'istanza demo è marcato
            self.set_font("testo", "B", 8)
            self.set_text_color(190, 0, 0)
            self.cell(0, 4, "DOCUMENTO DIMOSTRATIVO — istanza demo di Accesso Civico Online, nessuna PEC reale",
                      align="C", new_x="LMARGIN", new_y="NEXT")
            self.set_text_color(0)

    def footer(self):
        self.set_y(-12)
        self.set_font("testo", size=7)
        self.set_text_color(90)
        self.multi_cell(0, 3, f"{self.piede} · pagina {self.page_no()}/{{nb}}", align="C")


def _nuovo(piede: str) -> _Pdf:
    pdf = _Pdf(format="A4")
    pdf.piede = piede
    pdf.set_creator("Accesso Civico Online")
    pdf.set_margins(22, 20, 22)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_font("testo", "", str(FONT_TESTO))
    pdf.add_font("testo", "B", str(FONT_GRASSETTO))
    return pdf


def _riquadro_firma(pdf: _Pdf, v: Via, luogo: str, quando: date, casella, facsimile: bool = False) -> str | None:
    """FIR-R13/R14/R15: in fondo, mai spezzato; restituisce lo sha256 della firma apposta."""
    altezza = 45
    if pdf.get_y() + altezza > pdf.h - pdf.b_margin:
        pdf.add_page()
    pdf.ln(6)
    x = pdf.w - pdf.r_margin - 70
    pdf.set_font("testo", size=10)
    pdf.cell(0, 5, f"{luogo + ', ' if luogo else ''}{quando.strftime('%d/%m/%Y')}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(x)
    pdf.cell(70, 5, "Firma", align="C", new_x="LMARGIN", new_y="NEXT")
    apposta = None
    if facsimile:
        pdf.set_x(x - 30)
        pdf.multi_cell(100, 4, "FAC-SIMILE: firma e copia del documento d'identità omesse nell'anteprima",
                       align="C", border=1, new_x="LMARGIN", new_y="NEXT")
    elif v.firma is not None:
        png = archivio.leggi(v.firma.blob_id)  # in memoria, mai su disco in chiaro (FIR-R13)
        info = pdf.image(io.BytesIO(png), x=x + 10, y=pdf.get_y(), w=50, keep_aspect_ratio=True, h=25)
        pdf.set_y(pdf.get_y() + min(25, info.rendered_height) + 1)
        apposta = v.firma.sha256_png
    elif casella.e_domicilio_digitale:
        pdf.set_x(x - 30)
        pdf.multi_cell(100, 4, f"Firmato elettronicamente da {v.firmatario.denominazione}, trasmesso dal "
                               f"domicilio digitale {casella.indirizzo}", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(x)
    pdf.cell(70, 5, v.firmatario.denominazione, align="C", new_x="LMARGIN", new_y="NEXT")
    return apposta


def _corpo(pdf: _Pdf, testo: str):
    pdf.set_font("testo", size=10.5)
    for blocco in testo.split("\n\n"):
        blocco = blocco.strip("\n")
        if not blocco:
            continue
        if blocco.startswith("## "):
            pdf.set_font("testo", "B", 11.5)
            pdf.multi_cell(0, 7, blocco[3:], align="C", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("testo", size=10.5)
        else:
            pdf.multi_cell(0, 5.2, blocco, markdown=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2.5)


def _parte_pdf(titolo: str, dati: bytes, mime: str, piede: str) -> bytes:
    """Allegato come PDF: un'immagine diventa una pagina A4 con il titolo; un PDF resta com'è."""
    if mime == "application/pdf":
        return dati
    pdf = _nuovo(piede)
    pdf.add_page()
    pdf.set_font("testo", "B", 11)
    pdf.cell(0, 8, titolo, new_x="LMARGIN", new_y="NEXT")
    pdf.image(io.BytesIO(dati), x=pdf.l_margin, w=pdf.epw, h=pdf.eph - 20, keep_aspect_ratio=True)
    return bytes(pdf.output())


def _pagine(dati: bytes) -> int:
    return len(PdfReader(io.BytesIO(dati)).pages)


@dataclass
class Generato:
    blob: object
    sha256_testo: str
    template: TemplateVersione
    firma_sha256: str | None
    pagine: int
    dati: bytes | None = None  # solo con ``salva=False`` (anteprima della prova a secco)


def _leggi_privato(sha256: str, oggetto: str, pratica, tipo: str) -> bytes:
    """07 SEC-R09/SEC-R14: ogni lettura di un documento d'identità, delega o visura scrive una riga di audit con
    il motivo (es. «richiesta pratica ACO-2026-7K3Q9M»). Solo il worker che compone il PDF lo legge qui."""
    from aco.api import audit

    dati = archivio.leggi(sha256)
    audit.scrivi("documento.lettura", canale="sistema", oggetto=oggetto,
                 motivo=f"{tipo} pratica {getattr(pratica, 'codice', None) or '?'}")
    return dati


def genera(pratica, tipo: str, *, oggi: date | None = None, salva: bool = True, facsimile: bool = False,
           tv: TemplateVersione | None = None, **extra) -> Generato:
    """Compone il PDF unico (PDF-R01): 1) testo con riquadro firma; 3) documento d'identità; 4) delega.
    ``salva=False``: niente blob né eventi. ``facsimile=True`` (solo con ``salva=False``, anteprima della prova a
    secco, CAM-R11): senza firma né documento d'identità, quindi nessun evento ``firma.apposta`` dovuto (FIR-R12);
    con ``tv`` dato non scrive nel database."""
    if facsimile and salva:
        raise ValueError("un fac-simile non si archivia")
    oggi = oggi or date.today()
    v = via(pratica, oggi)
    tv = tv or versione_della_pratica(pratica, tipo)
    allegati = []
    if v.documento is not None and not facsimile:
        b = v.documento.blob
        allegati.append(("Copia del documento d'identità del richiedente",
                         _leggi_privato(b.sha256, f"documento:{v.documento.id}", pratica, tipo), b.tipo_mime))
    if v.delega is not None:
        allegati.append(("Atto di delega o visura",
                         _leggi_privato(v.delega.sha256, f"blob:{v.delega.sha256[:16]}", pratica, tipo),
                         v.delega.tipo_mime))
    allegati += extra.pop("allegati", [])
    luogo = (v.firmatario.dati_personali or {}).get("luogo") or settings.CONF.luogo_firma
    ctx = contesto(pratica, v, **extra)

    def principale(elenco: str):
        ctx["allegati_testo"] = elenco
        testo = rendi(tipo, ctx, tv.versione)
        sha_testo = hashlib.sha256(testo.encode("utf-8")).hexdigest()
        pdf = _nuovo(f"Pratica {pratica.codice} · modello {tipo} v{tv.versione} · impronta del testo sha256 "
                     f"{sha_testo} · Accesso Civico Online")
        pdf.set_title(f"{pratica.codice} — {tipo.replace('_', ' ')}")
        pdf.add_page()
        _corpo(pdf, testo)
        firma = _riquadro_firma(pdf, v, luogo, oggi, pratica.casella, facsimile)
        return bytes(pdf.output()), sha_testo, firma

    piede = f"Pratica {pratica.codice} · allegato"
    parti = [_parte_pdf(t, d, m, piede) for t, d, m in allegati]

    def elenco(n_principale):
        if not parti:
            return "nessuno"
        pagina, voci = n_principale + 1, []
        for (t, _, _), p in zip(allegati, parti):
            voci.append(f"{t.lower()} (pagina {pagina})")
            pagina += _pagine(p)
        return "; ".join(voci)

    corpo, sha_testo, firma = principale(elenco(1))
    n = _pagine(corpo)
    corpo, sha_testo, firma = principale(elenco(n))  # seconda passata con i numeri di pagina giusti
    w = PdfWriter()
    for p in [corpo, *parti]:
        w.append(PdfReader(io.BytesIO(p)))
    w.add_metadata({"/Title": f"{pratica.codice} {tipo}", "/Creator": "Accesso Civico Online"})
    out = io.BytesIO()
    w.write(out)
    dati = out.getvalue()
    if not salva:
        return Generato(None, sha_testo, tv, firma, _pagine(dati), dati)
    with transaction.atomic():
        blob = archivio.salva(dati, tipo_mime="application/pdf", nome_origine=f"{pratica.codice}-{tipo}.pdf",
                              privato=True, contiene_dati_personali=True)
        comuni = dict(pratica_id=pratica.id, ente_id=pratica.ente_id, campagna_id=pratica.campagna_id)
        eventi.scrivi("pdf.generato", dati={"tipo": tipo, "sha256": blob.sha256, "sha256_testo": sha_testo,
                                            "template": f"{tv.template.codice} v{tv.versione}",
                                            "via": v.regola, "allegati": len(parti)}, **comuni)
        if firma:  # FIR-R12: evento privato
            eventi.scrivi("firma.apposta", dati={"firma_id": v.firma.id, "sha256_png": firma,
                                                 "sha256_pdf": blob.sha256, "origine": v.firma.origine,
                                                 "tipo": tipo}, **comuni)
    return Generato(blob, sha_testo, tv, firma, _pagine(dati))
