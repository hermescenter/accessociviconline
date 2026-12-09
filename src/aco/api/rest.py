# SPDX-License-Identifier: AGPL-3.0-or-later
"""API REST con django-ninja (07 § 4): pubblica in sola lettura e privata con token Bearer.

OpenAPI su /api/v1/openapi.json, documentazione su /api/v1/docs. Non esiste alcun «invio immediato»:
invia solo lo scheduler (04). L'approvazione di una campagna si fa solo da sessione web o CLI locale:
con un token risponde 403 (07 § 4.2, API-R22).
"""
from datetime import date, datetime
from typing import Any

import hashlib
import json

from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from ninja import NinjaAPI, Query, Router, Schema, Status
from ninja.errors import HttpError
from ninja.pagination import LimitOffsetPagination, paginate
from ninja.security import HttpBearer

from aco.api import azioni as A
from aco.api import frequenza as F
from aco.api import letture as L
from aco.api import token as tok


class Mappata:
    """Queryset pigro serializzato solo sulla pagina richiesta (riuso della paginazione di ninja)."""

    def __init__(self, qs, fn):
        self.qs, self.fn = qs, fn

    def count(self):
        return self.qs.count()

    def __len__(self):
        return self.count()

    def __getitem__(self, s):
        return [self.fn(x) for x in self.qs[s]]


class Pagina(LimitOffsetPagination):
    class Input(Schema):
        limit: int = 50
        offset: int = 0

    def paginate_queryset(self, queryset, pagination: Input, **params):
        pagination.limit = max(1, min(pagination.limit, 500))
        return super().paginate_queryset(queryset, pagination, **params)


def _token_in_query(request):
    for k in ("token", "access_token", "api_key"):
        if request.GET.get(k, "").startswith("aco_"):
            tok.revoca_se_esposto(request.GET[k])
            raise HttpError(400, "token nella query string: revocato (API-R19)")


class Pubblico:
    """Nessuna autenticazione, ma anche qui un token in query si revoca (API-R19)."""

    def __call__(self, request: HttpRequest):
        _token_in_query(request)
        return True


class Token(HttpBearer):
    def __call__(self, request: HttpRequest):
        _token_in_query(request)
        return super().__call__(request)

    def authenticate(self, request, token):
        t = tok.verifica(token)
        if t is not None:
            if not tok.ha_ambito(t, "api"):  # MCP-R13: token limitato a MCP
                raise HttpError(403, "token senza ambito «api» (vale solo per MCP)")
            request.utente = t.utente
        return t


api = NinjaAPI(title="Accesso Civico Online", version="1", urls_namespace="api_v1",
               description="API pubblica (sola lettura) e privata (token). Esempi in docs/api.md.")


@api.exception_handler(L.NonTrovato)
def _non_trovato(request, exc):
    return api.create_response(request, {"detail": "non trovato"}, status=404)


# ---------------------------------------------------------------- pubblica (07 § 4.1)

pub = Router(tags=["pubblica"], auth=Pubblico())


@pub.get("/campagne", response=list[dict])
@paginate(Pagina)
def campagne_pubbliche(request):
    return Mappata(L.campagne_pubbliche(), L.campagna)


@pub.get("/campagne/{codice}", response=dict)
def campagna_pubblica(request, codice: str):
    return L.campagna(L.campagna_pubblica(codice))


@pub.get("/campagne/{codice}/pratiche", response=list[dict])
@paginate(Pagina)
def pratiche_pubbliche(request, codice: str, stato: str | None = None, esito: str | None = None,
                       ente: str | None = None):
    return Mappata(L.pratiche_pubbliche(codice, stato=stato, esito=esito, ente=ente), L.pratica_pubblica)


@pub.get("/campagne/{codice}/eventi", response=list[dict])
@paginate(Pagina)
def eventi_pubblici(request, codice: str, dopo: int = 0):
    return Mappata(L.eventi_pubblici(codice, dopo), L.evento)


@pub.get("/campagne/{codice}/statistiche", response=dict)
def statistiche_pubbliche(request, codice: str):
    return L.statistiche(codice)


@pub.get("/pratiche/{codice}", response=dict)
def pratica_pubblica(request, codice: str):
    return L.pratica_pubblica(L.pratica_pubblica_per_codice(codice))


@pub.get("/enti", response=list[dict])
@paginate(Pagina)
def cerca_enti(request, testo: str = "", categoria: str | None = None, regione: str | None = None):
    return Mappata(L.cerca_enti(testo, categoria=categoria, regione=regione), L.ente)


@pub.get("/enti/{codice_ipa}", response=dict)
def ente(request, codice_ipa: str):
    return L.ente(L.ente_per_codice(codice_ipa))


@pub.get("/ambito", response=list[dict])
@paginate(Pagina)
def ambiti(request, esito: str | None = None):
    """18 AMB-R06: ambito soggettivo per ente (dati pubblici dell'osservatorio, nessun dato personale)."""
    from aco.enti import ambito
    from aco.enti.models import AmbitoSoggettivo

    qs = AmbitoSoggettivo.objects.select_related("import_fonte").order_by("codice_fiscale")
    return Mappata(qs.filter(esito=esito) if esito else qs, ambito.documento)


@pub.get("/ambito/{codice_fiscale}", response=dict)
def ambito_ente(request, codice_fiscale: str):
    from aco.enti import ambito

    a = ambito.per_ente(codice_fiscale)
    if a is None:
        raise HttpError(404, "nessun record di ambito per questo codice fiscale")
    return ambito.documento(a)


@pub.get("/registro", response=list[dict])
@paginate(Pagina)
def registro_pubblico(request, dopo: int = 0):
    """Registro pubblico: eventi pubblici delle campagne pubbliche uscite dalla bozza (API-R12), append-only."""
    return Mappata(L.registro_pubblico(dopo), L.evento)


# ---------------------------------------------------------------- privata (07 § 4.2)

@pub.get("/campagne/{codice}/kpi")
def kpi_pubblici(request, codice: str, formato: str = "json"):
    """KPI pubblici di una campagna pubblica (20 ANR-R33): solo aggregati, nessun valore estratto per pratica."""
    from aco.risposte import kpi

    d = kpi.kpi_campagna(L.campagna_pubblica(codice), solo_pubblici=True)
    if formato == "csv":
        return HttpResponse(kpi.csv_kpi(d), content_type="text/csv; charset=utf-8")
    return d


@pub.get("/categorie", response=list[dict])
def categorie_pubbliche(request):
    """Categorie di richiesta (17 CAT-R07): modelli senza dati personali, leggibili da tutti."""
    from aco.campagne import categorie

    return categorie.elenco()


@pub.get("/categorie/{codice}", response=dict)
def categoria_pubblica(request, codice: str, versione: int | None = None):
    from aco.campagne import categorie

    try:
        return categorie.documento(categorie.trova(f"{codice}@{versione}" if versione else codice))
    except categorie.CategoriaNonValida as e:
        raise HttpError(404, str(e)) from e


priv = Router(tags=["privata"], auth=Token())


class CampagnaIn(Schema):
    codice: str
    titolo: str
    pubblica: bool = False
    tipo: str = "generalizzato"
    richiedente: int | None = None
    casella: str | None = None
    limiti: dict[str, Any] | None = None
    descrizione: str | None = None
    ident_esterno: str | None = None
    categoria_richiesta: str | None = None  # 17 CAT-R10: «codice» o «codice@n»
    caselle_invio: list[str] | None = None  # 04 CAM-R03b: altre caselle di invio del pool (id o indirizzo)
    casella_ricezione: str | None = None  # 04 CAM-R03c: domicilio digitale per le risposte


class CampagnaPatch(Schema):
    titolo: str | None = None
    descrizione: str | None = None
    pubblica: bool | None = None
    limiti: dict[str, Any] | None = None
    ident_esterno: str | None = None
    casella: str | None = None
    categoria_richiesta: str | None = None
    caselle_invio: list[str] | None = None
    casella_ricezione: str | None = None


class RipiegoIn(Schema):
    ricevute: list[str] = []
    decisione: str | None = None  # parziale_utile | riesame; vuota = proposta delle regole
    nota: str | None = None


class BozzaIn(Schema):
    codice_ipa: str
    documenti: list[str]
    cig: list[str] | None = None  # ≤ 10 contratti dello stesso ente, gli stessi tipi di documento per ciascuno
    tipo: str = "generalizzato"
    richiedente: int | None = None
    casella: str | None = None
    periodo: str | None = None
    finalita: str | None = None
    chiave_idempotenza: str | None = None


class EntiIn(Schema):
    righe: list[dict[str, Any]] = []
    variabili_comuni: dict[str, Any] | None = None
    categoria: str | None = None
    regione: str | None = None
    codici: list[str] | None = None


class NotaIn(Schema):
    nota: str | None = None
    motivo: str | None = None


class ClassificaIn(Schema):
    messaggio_id: int
    sha256_input: str
    classificazione: dict[str, Any]
    modello_dichiarato: str | None = None


class DecisioneIn(Schema):
    tipo: str | None = None  # vuoto = conferma la proposta
    motivi_diniego: list[str] | None = None
    # revisioni che non sono interpretazioni: collega, estraneo (posta), estranea (ricevuta orfana), chiudi
    azione: str | None = None
    codice: str | None = None
    message_id: str | None = None
    decisione: str | None = None
    nota: str | None = None


class DifensoreIn(Schema):
    difensore: str | None = None
    il: date | None = None
    notificato: bool = False


class EsitoDifensoreIn(Schema):
    esito: str
    il: date | None = None
    nota: str | None = None


def _corpo(request, schema):
    """Corpo JSON facoltativo."""
    if request.body and request.content_type == "application/json":
        try:
            return schema.model_validate_json(request.body)
        except ValueError as e:
            raise HttpError(422, str(e)) from e
    return schema()


def _servizi():
    from aco.campagne import servizi

    return servizi


def _err(e):
    raise HttpError(409, str(e)) from e


@priv.get("/campagne", response=list[dict])
@paginate(Pagina)
def campagne(request):
    return Mappata(L.campagne_private(request.utente), lambda c: L.campagna(c, privata=True))


@priv.post("/campagne", response={201: dict})
def crea_campagna(request, dati: CampagnaIn):
    from aco.pratiche.models import CasellaPec, Richiedente

    S = _servizi()
    u = request.utente
    rich = Richiedente.objects.filter(utente=u, **({"id": dati.richiedente} if dati.richiedente else {})).first()
    if rich is None:
        raise HttpError(422, "richiedente non trovato fra i propri")
    cas = CasellaPec.objects.filter(richiedente=rich)
    if dati.casella:
        cas = cas.filter(indirizzo__iexact=dati.casella) if "@" in dati.casella else cas.filter(id=int(dati.casella))
    else:  # senza indicazione, una casella che invia (02 PEC-R03f)
        cas = cas.exclude(ruolo="ricezione").order_by("id")
    cas = cas.first()
    if cas is None:
        raise HttpError(422, "casella PEC non trovata fra quelle del richiedente")
    try:
        c = S.crea(utente=u, codice=dati.codice, titolo=dati.titolo, richiedente=rich, casella=cas,
                   pubblica=dati.pubblica, tipo=dati.tipo, limiti=dati.limiti, descrizione=dati.descrizione,
                   ident_esterno=dati.ident_esterno, attore=f"token:{request.auth.prefisso}",
                   categoria=dati.categoria_richiesta, caselle_invio=dati.caselle_invio,
                   casella_ricezione=dati.casella_ricezione)
    except S.CampagnaNonAmmessa as e:
        raise HttpError(422, str(e)) from e
    except Exception as e:
        if "UNIQUE" in str(e) or "CHECK" in str(e):
            raise HttpError(409, f"codice non valido o già usato: {dati.codice}") from e
        raise
    return Status(201, L.campagna(c, privata=True))


def etag_campagna(d: dict) -> str:
    """ETag forte della rappresentazione privata della campagna (API-R08): lo stesso in GET e in PATCH."""
    return '"' + hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:32] + '"'


@priv.get("/campagne/{codice}", response=dict)
def campagna(request, codice: str, response: HttpResponse):
    d = L.campagna(L.campagna_privata(request.utente, codice), privata=True)
    response["ETag"] = etag_campagna(d)
    return d


@priv.patch("/campagne/{codice}", response=dict)
def modifica_campagna(request, codice: str, dati: CampagnaPatch, response: HttpResponse):
    """Modifica in ``bozza`` o ``prova_a_secco`` (riporta a ``bozza``). ``If-Match`` obbligatorio con l'ETag
    dell'ultima lettura: manca → 428, non coincide → 412 (API-R08)."""
    S = _servizi()
    c = L.campagna_privata(request.utente, codice)
    se = request.headers.get("If-Match")
    if not se:
        raise HttpError(428, "serve If-Match con l'ETag di GET /campagne/{codice} (API-R08)")
    with transaction.atomic():
        attuale = etag_campagna(L.campagna(c, privata=True))
        if se.strip() != "*" and attuale not in [x.strip().removeprefix("W/") for x in se.split(",")]:
            raise HttpError(412, "la campagna è cambiata dall'ultima lettura: rileggila (API-R08)")
        try:
            c = S.modifica(c, dati.model_dump(exclude_unset=True), attore=f"token:{request.auth.prefisso}")
        except S.CampagnaNonAmmessa as e:
            _err(e)
    d = L.campagna(c, privata=True)
    response["ETag"] = etag_campagna(d)
    return d


@priv.post("/campagne/{codice}/enti", response=dict)
def carica_enti(request, codice: str):
    """Corpo JSON (``EntiIn``) o CSV (``Content-Type: text/csv``); righe dello stesso ente accorpate (API-R13)."""
    S = _servizi()
    c = L.campagna_privata(request.utente, codice)
    if request.content_type == "text/csv":
        try:
            righe, comuni = S.righe_da_csv(request.body.decode("utf-8")), None
        except UnicodeDecodeError as e:
            raise HttpError(422, "CSV non in UTF-8") from e
        except S.CampagnaNonAmmessa as e:
            raise HttpError(422, str(e)) from e
    else:
        dati = _corpo(request, EntiIn)
        righe, comuni = list(dati.righe), dati.variabili_comuni
        if dati.categoria or dati.regione or dati.codici:
            righe += S.righe_da_filtri(categoria=dati.categoria, regione=dati.regione, codici=dati.codici)
    if len(righe) > 50_000:
        raise HttpError(413, "massimo 50.000 righe")
    try:
        return S.carica_righe(c, righe, variabili_comuni=comuni, attore=f"token:{request.auth.prefisso}")
    except S.CampagnaNonAmmessa as e:
        _err(e)


@priv.post("/campagne/{codice}/prova", response=dict)
def prova(request, codice: str):
    """Stessa funzione dello strumento MCP ``prova_campagna`` (MCP-R20)."""
    try:
        return A.prova(request.utente, codice, attore=f"token:{request.auth.prefisso}")
    except A.NonAmmessa as e:
        _err(e)


@priv.get("/campagne/{codice}/prova/{codice_ipa}.pdf")
def prova_pdf(request, codice: str, codice_ipa: str):
    """PDF della richiesta che partirebbe all'ente (codice ``ACO-PROVA``); nessun invio, nessuno slot."""
    from django.http import HttpResponse

    from aco.pratiche.pdf import ViaNonValida

    S = _servizi()
    c = L.campagna_privata(request.utente, codice)
    if c.stato != "prova_a_secco":
        raise HttpError(409, f"anteprima solo dopo una prova a secco riuscita (stato: {c.stato})")
    try:
        g = S.anteprima_pdf(c, codice_ipa)
    except S.CampagnaNonAmmessa as e:
        raise HttpError(404, str(e)) from e
    except ViaNonValida as e:
        raise HttpError(409, str(e)) from e
    resp = HttpResponse(g.dati, content_type="application/pdf")
    resp["X-Sha256-Testo"] = g.sha256_testo
    resp["Content-Disposition"] = f'inline; filename="prova-{codice}-{codice_ipa}.pdf"'
    return resp


@priv.post("/campagne/{codice}/approvazione", response=dict)
def approvazione(request, codice: str):
    L.campagna_privata(request.utente, codice)
    raise HttpError(403, "l'approvazione si fa solo da sessione web o CLI locale (07 § 4.2, API-R22)")


@priv.get("/campagne/{codice}/riesame", response=dict)
def riesame_anteprima(request, codice: str):
    """Riesame in blocco delle mancate risposte (03 WF-R09, D-05): anteprima di ciò che si confermerebbe.
    La conferma invia PEC agli enti, quindi è un'approvazione: solo sessione web o CLI (API-R22)."""
    from aco.pratiche import seguiti

    c = L.campagna_privata(request.utente, codice)
    q = seguiti.silenzi_da_riesaminare(c.pratiche.all())
    singoli = c.pratiche.filter(stato="riesame_da_decidere").exclude(id__in=q.values("id"))
    return {"campagna": c.codice, "totale": q.count(), "pratiche": list(q.values_list("codice", flat=True)[:1000]),
            "fuori_dal_blocco": {"totale": singoli.count(),
                                 "motivo": "dinieghi e accesso semplice: riesame o potere sostitutivo singoli"},
            "conferma": f"dalla web (/io/campagne/{c.codice}/) o con «aco pratica riesame --silenzi "
                        f"--campagna {c.codice} --conferma»"}


@priv.post("/campagne/{codice}/riesame", response=dict)
def riesame_blocco(request, codice: str):
    L.campagna_privata(request.utente, codice)
    raise HttpError(403, "il riesame in blocco si conferma solo da sessione web o CLI locale (API-R22, WF-R09)")


@priv.post("/campagne/{codice}/attivazione", response=dict)
def attivazione(request, codice: str):
    """Corpo facoltativo ``{"nota": ...}``: obbligatorio per riprendere una campagna sospesa (SCH-R42)."""
    S = _servizi()
    dati = _corpo(request, NotaIn)
    c = L.campagna_privata(request.utente, codice)
    if c.stato == "sospesa":  # SCH-R42: la ripresa la decide una persona, come l'approvazione
        raise HttpError(403, "la ripresa di una campagna sospesa si fa solo da sessione web o CLI locale")
    try:
        c = S.avvia(c, attore=f"token:{request.auth.prefisso}",
                    nota=dati.nota)
    except S.CampagnaNonAmmessa as e:
        _err(e)
    return L.campagna(c, privata=True)


@priv.post("/campagne/{codice}/sospensione", response=dict)
def sospensione(request, codice: str):
    S = _servizi()
    dati = _corpo(request, NotaIn)
    try:
        c = S.sospendi(L.campagna_privata(request.utente, codice), dati.motivo or "sospensione manuale",
                       attore=f"token:{request.auth.prefisso}")
    except S.CampagnaNonAmmessa as e:
        _err(e)
    return L.campagna(c, privata=True)


@priv.get("/campagne/{codice}/statistiche", response=dict)
def statistiche(request, codice: str):
    return L.statistiche(codice, privata_utente=request.utente)


@priv.get("/pratiche", response=list[dict])
@paginate(Pagina)
def pratiche(request, campagna: str | None = None, stato: str | None = None,
             aggiornate_dopo: datetime | None = None):
    return Mappata(L.pratiche_private(request.utente, campagna=campagna, stato=stato, aggiornate_dopo=aggiornate_dopo),
                   L.pratica_privata)


@priv.post("/pratiche", response={201: dict})
def crea_bozza(request, dati: BozzaIn):
    """Pratica singola in ``bozza`` (13 MCP-R18, stessa funzione di ``crea_bozza_pratica``): nessun invio;
    si approva dalla web (``url_approvazione``) o dalla CLI."""
    try:
        r = A.crea_bozza(request.utente, **dati.model_dump(), origine="api", attore=f"token:{request.auth.prefisso}")
    except ValueError as e:
        raise HttpError(422, str(e)) from e
    except A.NonAmmessa as e:
        _err(e)
    return Status(201, r)


@priv.get("/pratiche/{codice}", response=dict)
def pratica(request, codice: str):
    return L.pratica_privata(L.pratica_privata_per_codice(request.utente, codice))


@priv.get("/pratiche/{codice}/ripiego", response=dict)
def ripiego_proposta(request, codice: str):
    """Voci di ripiego pertinenti ai motivi del diniego, con l'indizio di presenza nella risposta (17 § 6)."""
    from aco.risposte import ripiego

    return ripiego.proposta(L.pratica_privata_per_codice(request.utente, codice))


@priv.post("/pratiche/{codice}/ripiego", response=dict)
def ripiego_valuta(request, codice: str, dati: RipiegoIn):
    """Registra il confronto con il ripiego: «parziale_utile» chiude la pratica (esito parziale), «riesame»
    prepara gli argomenti; il riesame si invia poi come sempre (CAT-R33)."""
    from aco.risposte import ripiego

    p = L.pratica_privata_per_codice(request.utente, codice)
    try:
        ripiego.valuta(p, request.utente, dati.ricevute, decisione=dati.decisione, nota=dati.nota,
                       attore=f"token:{request.auth.prefisso}")
    except ripiego.NonValutabile as e:
        raise HttpError(409, str(e)) from e
    p.refresh_from_db()
    return L.pratica_privata(p)


# ---------------------------------------------------------------- scambi della pratica (08 § 8.3, 20 § 2bis, D-32)

class MetadatiIn(Schema):
    """Correzione umana della scheda di un file (20 ANR-R08): solo i campi indicati cambiano."""
    che_cosa: str | None = None
    categoria: str | None = None
    titolo: str | None = None
    autore: str | None = None
    data: str | None = None
    protocollo: str | None = None
    cig: list[str] | None = None
    voci_richieste: list[int] | None = None
    soddisfa: str | None = None
    voce_ripiego: str | None = None
    sintesi: str | None = None
    nota: str | None = None


def _json_scambio(s: dict, codice: str) -> dict:
    base = f"/api/v1/pratiche/{codice}/messaggi/{s['id']}/file"

    def nodo(x: dict) -> dict:
        y = {k: v for k, v in x.items() if k != "figli"}
        if "data" in y:
            y["data"] = L._iso(y["data"])
        if x["tipo_nodo"] != "cartella" and s["completo"]:
            y["url"] = f"{base}/{x['n']}"
        y["figli"] = [nodo(f) for f in x["figli"]]
        return y

    return {**s, "data": L._iso(s["data"]), "consegnato_il": L._iso(s["consegnato_il"]),
            "allegati": [nodo(x) for x in s["allegati"]]}


@priv.get("/pratiche/{codice}/scambi", response=dict)
def scambi_pratica(request, codice: str):
    """Conversazione della pratica in ordine cronologico, con allegati ad albero e scheda di ogni file (D-32)."""
    from aco.risposte import scambi

    p = L.pratica_privata_per_codice(request.utente, codice)
    return {"pratica": p.codice, "formato": "aco.scambi/1",
            "messaggi": [_json_scambio(x, p.codice) for x in scambi.conversazione(p, titolare=True)]}


def _riga_file(request, codice: str, mid: int, numero: int):
    from aco.risposte import scambi

    p = L.pratica_privata_per_codice(request.utente, codice)
    m = p.messaggi.filter(id=mid).first()
    r = scambi.riga_scaricabile(m, numero) if m else None
    if r is None:
        raise L.NonTrovato(f"{codice}/{mid}/{numero}")
    return m, r


@priv.get("/pratiche/{codice}/messaggi/{mid}/file/{numero}")
def file_messaggio(request, codice: str, mid: int, numero: int):
    """Un file o un contenitore originale (ZIP, email allegata) di un messaggio; i .p7m arrivano già sbustati."""
    from aco.risposte import scambi

    return scambi.risposta_http(_riga_file(request, codice, mid, numero)[1])


@priv.post("/pratiche/{codice}/messaggi/{mid}/file/{numero}/scheda", response=dict)
def scheda_correggi(request, codice: str, mid: int, numero: int, dati: MetadatiIn):
    """Correzione umana della scheda dei metadati di un file ricevuto: riga nuova con l'autore (20 ANR-R08)."""
    from aco.risposte import descrivi, scambi

    m, r = _riga_file(request, codice, mid, numero)
    if m.direzione != "entrata":
        raise HttpError(409, "solo i file ricevuti hanno una scheda")
    valori = dati.model_dump(exclude_unset=True)
    nota = valori.pop("nota", None)
    try:
        descrivi.correggi(r, request.utente, valori, nota=nota)
    except ValueError as e:
        raise HttpError(422, str(e)) from e
    return scambi.scheda(r, None, scambi._voci(m), [])


# ---------------------------------------------------------------- categorie di richiesta (17)

@priv.get("/categorie", response=list[dict])
def categorie_elenco(request):
    from aco.campagne import categorie

    return categorie.elenco()


@priv.get("/categorie/{codice}")
def categoria_leggi(request, codice: str, versione: int | None = None, formato: str = "json"):
    """Documento ``aco.categoria-richiesta/1``; ``formato=yaml`` restituisce il file YAML (CAT-R06)."""
    from aco.campagne import categorie

    try:
        cv = categorie.trova(f"{codice}@{versione}" if versione else codice)
        if formato == "yaml":
            return HttpResponse(categorie.esporta(cv, "yaml"), content_type="application/yaml; charset=utf-8")
        if formato != "json":
            raise categorie.CategoriaNonValida(f"formato non previsto: {formato}")
    except categorie.CategoriaNonValida as e:
        raise HttpError(404 if "non trovata" in str(e) else 422, str(e)) from e
    return categorie.documento(cv)


@priv.post("/categorie", response={201: list[dict]})
def categoria_importa(request):
    """Corpo JSON o YAML (``Content-Type: application/yaml``): una categoria o un elenco. Stesso contenuto
    dell'ultima versione = nessuna versione nuova (``nuova_versione: false``)."""
    from aco.campagne import categorie

    if len(request.body) > 1_000_000:
        raise HttpError(413, "massimo 1 MB")
    try:
        esito = categorie.importa(request.body, utente=request.utente, attore=f"token:{request.auth.prefisso}")
    except categorie.CategoriaNonValida as e:
        raise HttpError(422, str(e)) from e
    except PermissionError as e:
        raise HttpError(403, str(e)) from e
    return Status(201, esito)


@priv.get("/pratiche/{codice}/messaggi", response=list[dict])
def messaggi(request, codice: str):
    return [L.messaggio(m) for m in L.messaggi_pratica(request.utente, codice)]


@priv.get("/eventi", response=list[dict])
@paginate(Pagina)
def eventi(request, dopo: int = 0):
    return Mappata(L.eventi_privati(request.utente, dopo), L.evento)


@priv.get("/revisioni", response=list[dict])
@paginate(Pagina)
def revisioni(request, tipo: str | None = None):
    return Mappata(L.revisioni(request.utente, tipo), L.revisione)


def _decisione_altra(request, r, dati: DecisioneIn) -> dict:
    """Smistamento della posta, ricevute orfane, anomalie e scadenze: stessi servizi della web e della CLI. La
    segnalazione ANAC no: si decide solo da sessione web o CLI (API-R22)."""
    from aco.pec import smistamento
    from aco.pratiche import revisioni as R

    if r.tipo == "segnalazione_anac":
        raise HttpError(403, "segnalazione ANAC: decisione solo da sessione web o CLI locale (API-R22)")
    attore = f"token:{request.auth.prefisso}"
    try:
        if r.tipo == "messaggio_non_collegato" and dati.azione == "collega":
            p = smistamento.collega(r.messaggio, attore=attore, codice=dati.codice, nota=dati.nota)
            return {"revisione_id": r.id, "pratica": L.pratica_privata(p)}
        if r.tipo == "messaggio_non_collegato" and dati.azione == "estraneo":
            smistamento.estraneo(r.messaggio, attore=attore, nota=dati.nota)
        elif r.tipo == "ricevuta_orfana" and dati.azione in ("collega", "estranea"):
            smistamento.ricevuta(r, dati.azione, attore=attore, message_id=dati.message_id, nota=dati.nota)
        elif dati.azione == "chiudi" and r.tipo not in ("messaggio_non_collegato", "ricevuta_orfana"):
            R.chiudi(r, dati.decisione or "presa_visione", attore=attore, nota=dati.nota)
        else:
            raise HttpError(422, f"azione {dati.azione!r} non prevista per una revisione {r.tipo}")
    except (smistamento.NonCollegabile, R.NonDecidibile) as e:
        raise HttpError(409, str(e)) from e
    r.refresh_from_db()
    return {"revisione_id": r.id, "stato": r.stato, "decisione": r.decisione}


@priv.post("/revisioni/{rid}/decisione", response=dict)
def decisione(request, rid: int, dati: DecisioneIn):
    """Conferma o correzione di una interpretazione (05 LLM-R42); per gli altri tipi ``azione`` (#21)."""
    from aco.risposte import interpreta

    r = L.revisioni(request.utente).filter(id=rid).first()
    if r is None:
        raise L.NonTrovato(rid)
    if r.tipo != "interpretazione" or r.messaggio_id is None:
        return _decisione_altra(request, r, dati)
    correzione = {k: v for k, v in {"tipo": dati.tipo, "motivi_diniego": dati.motivi_diniego}.items() if v is not None}
    try:
        i = interpreta.conferma(r.messaggio, request.utente, dati=correzione or None)
    except ValueError as e:
        raise HttpError(422, str(e)) from e
    return {"interpretazione_id": i.id, "tipo": i.tipo, "pratica": L.pratica_privata(r.messaggio.pratica)}


# ---------------------------------------------------------------- azioni sulla pratica (03 § 5, #21)

@priv.post("/pratiche/{codice}/difensore-civico", response=dict)
def difensore_civico(request, codice: str, dati: DifensoreIn):
    """T25: registra il ricorso (depositato fuori da ACO) al difensore civico; nessun invio."""
    from aco.pratiche import manuali

    p = L.pratica_privata_per_codice(request.utente, codice)
    try:
        manuali.difensore_civico(p, attore=f"token:{request.auth.prefisso}", difensore=dati.difensore, il=dati.il,
                                 notificato=dati.notificato)
    except manuali.NonAmmesso as e:
        raise HttpError(409, str(e)) from e
    p.refresh_from_db()
    return L.pratica_privata(p)


@priv.post("/pratiche/{codice}/esito-difensore", response=dict)
def esito_difensore(request, codice: str, dati: EsitoDifensoreIn):
    """T26: esito del difensore civico (se dà ragione, S_conf = +30 giorni)."""
    from aco.pratiche import manuali

    p = L.pratica_privata_per_codice(request.utente, codice)
    try:
        manuali.esito_difensore(p, dati.esito, attore=f"token:{request.auth.prefisso}", il=dati.il, nota=dati.nota)
    except manuali.NonAmmesso as e:
        raise HttpError(409, str(e)) from e
    p.refresh_from_db()
    return L.pratica_privata(p)


@priv.post("/pratiche/{codice}/correzione-destinatario", response=dict)
def correzione_destinatario(request, codice: str):
    L.pratica_privata_per_codice(request.utente, codice)
    raise HttpError(403, "T08 rimette in coda un invio verso l'ente: solo da sessione web o CLI locale (API-R22)")


@priv.post("/pratiche/{codice}/riformulazione", response=dict)
def riformulazione(request, codice: str):
    L.pratica_privata_per_codice(request.utente, codice)
    raise HttpError(403, "T16 invia la riformulazione all'ente: solo da sessione web o CLI locale (API-R22)")


@priv.post("/pratiche/{codice}/segnalazione-anac", response=dict)
def segnalazione_anac(request, codice: str):
    L.pratica_privata_per_codice(request.utente, codice)
    raise HttpError(403, "la segnalazione ANAC si prepara solo da sessione web o CLI locale (API-R22, PEC-R15b)")


@priv.get("/pubblicazione", response=list[dict])
def pubblicazione(request):
    """Documenti delle campagne pubbliche con la copia oscurata da rivedere (15 § 6). Pubblicarli resta una decisione
    di una persona da sessione web o CLI (ANO-R01)."""
    from aco.risposte import pubblica

    return [{"id": d.id, "pratica": d.pratica.codice, "file": d.nome_file, "oscuramento": d.oscuramento,
             "registro": d.oscuramenti} for d in pubblica.da_rivedere(request.utente)]


@priv.get("/classificazioni/coda", response=list[dict])
def coda_classificazioni(request, campagna: str | None = None, limite: int = 20):
    from aco.risposte import registro

    return registro.coda(request.utente, f"token:{request.auth.prefisso}", campagna=campagna, limite=limite)


@priv.post("/classificazioni", response=dict)
def classifica(request, dati: ClassificaIn):
    from aco.risposte import registro

    r = registro.classifica_esterna(request.utente, f"token:{request.auth.prefisso}", dati.messaggio_id,
                                    dati.sha256_input, dati.classificazione, dati.modello_dichiarato)
    if r.get("errori") == ["non trovato"]:
        raise L.NonTrovato(dati.messaggio_id)  # parità con l'MCP (CA-3): 404
    if "classificazione_id" not in r:
        raise HttpError(409, "; ".join(r["errori"]))
    return r


# ---------------------------------------------------------------- analisi delle risposte (20)

class DecisioneEstrazioneIn(Schema):
    azione: str
    valori: list[dict] | None = None
    nota: str | None = None


@priv.get("/schemi-estrazione", response=list[dict])
def schemi_elenco(request):
    from aco.risposte import schema_estrazione as SE

    return SE.elenco()


@priv.get("/schemi-estrazione/{codice}")
def schema_leggi(request, codice: str, versione: int | None = None, formato: str = "json"):
    """Documento ``aco.schema-estrazione/1``; ``formato=yaml`` restituisce il file YAML (ANR-R10)."""
    import yaml

    from aco.risposte import schema_estrazione as SE

    try:
        v = SE.trova(f"{codice}@{versione}" if versione else codice)
    except SE.SchemaNonValido as e:
        raise HttpError(404, str(e)) from e
    d = SE.documento(v)
    if formato == "yaml":
        return HttpResponse(yaml.safe_dump(d, allow_unicode=True, sort_keys=False),
                            content_type="application/yaml; charset=utf-8")
    return d


@priv.post("/schemi-estrazione", response={201: list[dict]})
def schema_importa(request):
    """Corpo JSON o YAML: uno schema o un elenco; stesso contenuto dell'ultima versione = nessuna versione nuova."""
    from aco.risposte import schema_estrazione as SE

    if len(request.body) > 1_000_000:
        raise HttpError(413, "massimo 1 MB")
    try:
        esito = SE.importa(request.body, utente=request.utente)
    except SE.SchemaNonValido as e:
        raise HttpError(422, str(e)) from e
    return Status(201, esito)


@priv.get("/campagne/{codice}/estrazioni")
def estrazioni(request, codice: str, dopo: int = 0, formato: str = "json"):
    """Metadati estratti dalle risposte (20 ANR-R40), lettura incrementale con ``dopo`` (id); CSV una riga per valore."""
    from aco.risposte import estrai

    righe = estrai.esporta_campagna(L.campagna_privata(request.utente, codice), dopo=dopo)
    if formato == "csv":
        return HttpResponse(estrai.csv_export(righe), content_type="text/csv; charset=utf-8")
    return {"campagna": codice, "formato": "aco.estrazione-export/1", "estrazioni": righe,
            "ultimo_id": max((r["id"] for r in righe), default=dopo)}


@priv.get("/campagne/{codice}/kpi")
def kpi_privati(request, codice: str, formato: str = "json"):
    """Tutti i KPI dello schema della campagna (o i predefiniti), JSON o CSV (20 ANR-R33)."""
    from aco.risposte import kpi

    d = kpi.kpi_campagna(L.campagna_privata(request.utente, codice))
    if formato == "csv":
        return HttpResponse(kpi.csv_kpi(d), content_type="text/csv; charset=utf-8")
    return d


@priv.post("/estrazioni/{eid}/decisione", response=dict)
def estrazione_decisione(request, eid: int, dati: DecisioneEstrazioneIn):
    """Conferma, corregge o scarta una proposta di estrazione: riga nuova con l'autore (20 ANR-R26)."""
    from aco.pratiche.models import Estrazione
    from aco.risposte import estrai

    x = Estrazione.objects.filter(id=eid).filter(
        Q(messaggio__pratica__richiedente__utente=request.utente)
        | Q(messaggio__pratica__campagna__creata_da=request.utente)).select_related("schema", "messaggio").first()
    if x is None:
        raise L.NonTrovato(eid)
    try:
        n = estrai.decidi(x, request.utente, dati.azione, valori=dati.valori, nota=dati.nota)
    except ValueError as e:
        raise HttpError(422, str(e)) from e
    return estrai.riga_export(n)


# ---------------------------------------------------------------- webhook (07 § 6)

class WebhookIn(Schema):
    campagna: str
    url: str
    eventi: list[str] | None = None


@priv.get("/webhook", response=list[dict])
def elenco_webhook(request):
    from aco.api import webhook as W
    from aco.pratiche.models import Webhook

    return [W.descrivi(w) for w in Webhook.objects.filter(campagna__creata_da=request.utente)
            .select_related("campagna").order_by("id")]


@priv.post("/webhook", response={201: dict})
def crea_webhook(request, dati: WebhookIn):
    """Il segreto (``whsec_…``) compare solo in questa risposta (07 § 4.3)."""
    from aco.api import webhook as W

    c = L.campagna_privata(request.utente, dati.campagna)
    try:
        w, segreto = W.crea(c, request.utente, dati.url, dati.eventi)
    except W.WebhookNonValido as e:
        raise HttpError(400, str(e)) from e
    return Status(201, W.descrivi(w) | {"segreto": segreto})


@priv.delete("/webhook/{wid}", response={204: None})
def elimina_webhook(request, wid: int):
    from aco.pratiche.models import Webhook

    w = Webhook.objects.filter(id=wid, campagna__creata_da=request.utente).first()
    if w is None:
        raise L.NonTrovato(wid)
    from aco.api import audit
    from aco.core import eventi

    with transaction.atomic():
        w.consegne.all().delete()
        eventi.scrivi("webhook.eliminato", campagna_id=w.campagna_id, dati={"webhook_id": w.id, "url": w.url})
        audit.scrivi("webhook.elimina", attore=f"utente:{request.utente.pk}", canale="api",
                     oggetto=f"webhook:{w.id}", ip=F.ip_client(request))
        w.delete()
    return Status(204, None)


api.add_router("/pub", pub)
api.add_router("", priv)

__all__ = ["api", "Query"]
