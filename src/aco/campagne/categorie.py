# SPDX-License-Identifier: AGPL-3.0-or-later
"""Categorie di richiesta (spec 17): il blocco di categoria del modello di richiesta come oggetto riusabile.

Una categoria dice a chi si scrive, che cosa si chiede (≤ 5 tipi di documento, chiesti per ciascuno dei ≤ 10 CIG
dello stesso ente; segnaposto come ``{cig}``), che cosa
non si chiede, che cosa basta in subordine per ciascun motivo ostativo (ripiego) e la finalità. Si importa ed
esporta in YAML o JSON (formato ``aco.categoria-richiesta/1``); ogni cambiamento crea una versione nuova,
immutabile (CAT-R03). Una campagna la referenzia; ogni riga può sovrascriverne le voci (CAT-R11).

Colla: pydantic valida, PyYAML legge e scrive; qui solo le regole di dominio.
"""
import hashlib
import json
import string
from datetime import datetime, timezone
from typing import Literal

import yaml
from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from aco.core import eventi
from aco.pratiche.models import CategoriaRichiesta, CategoriaRichiestaVersione, RuoloUtente

FORMATO = "aco.categoria-richiesta/1"
MAX_DOCUMENTI = 5  # CAM-R04: una richiesta chiede al massimo 5 TIPI di documento (per ciascun CIG, CAM-R04b)

# motivo ostativo -> (etichetta nel testo, base normativa predefinita); modello-richiesta.md, clausola di ripiego
MOTIVI_RIPIEGO = {
    "sicurezza": ("sicurezza pubblica o nazionale, sicurezza informatica", "art. 5-bis, comma 1, lett. a e b"),
    "interessi_economici": ("interessi economici e commerciali, segreti tecnici", "art. 5-bis, comma 2, lett. c"),
    "dati_personali": ("protezione dei dati personali", "art. 5-bis, comma 2, lett. a"),
    "onerosita": ("richiesta onerosa o «massiva»", "Circolare FOIA n. 2/2017; Linee guida ANAC n. 1309/2016, § 4.2"),
    "non_detenuto": ("documento non detenuto", "art. 5, comma 2"),
    "qualsiasi": ("qualsiasi limite dell'art. 5-bis", "art. 5-bis, comma 4"),
}
# Chiavi di variabile che una riga di campagna può sovrascrivere (CAT-R11)
SOVRASCRIVIBILI = ("documenti", "documenti_esclusi", "ripiego", "finalita", "periodo", "riferimento", "ufficio")


class CategoriaNonValida(ValueError):
    pass


class VoceRipiego(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: Literal[tuple(MOTIVI_RIPIEGO)]  # type: ignore[valid-type]
    base: str | None = None
    serve: list[str] = Field(min_length=1)
    rinuncia: list[str] = []


def _segnaposto(testo: str) -> list[str]:
    return [n for _, n, _, _ in string.Formatter().parse(testo) if n is not None]


class Categoria(BaseModel):
    """Documento ``aco.categoria-richiesta/1`` (17 § 3). ``versione`` e ``sha256`` si leggono e si ignorano."""
    model_config = ConfigDict(extra="forbid")
    formato: Literal["aco.categoria-richiesta/1"] = FORMATO
    codice: str = Field(pattern=r"^[a-z0-9-]{3,60}$")
    versione: int | None = None
    sha256: str | None = None
    nome: str = Field(min_length=3, max_length=200)
    descrizione: str | None = None
    tipo_accesso: Literal["generalizzato", "semplice"] = "generalizzato"
    base_giuridica: str = "art. 5, comma 2, d.lgs. 33/2013"
    destinatari: str = Field(min_length=3)
    categorie_ipa: list[str] = []
    riferimento: str = Field(min_length=3)
    periodo: str | None = None
    documenti_richiesti: list[str] = Field(min_length=1, max_length=MAX_DOCUMENTI)
    variabili_obbligatorie: list[str] = []  # CAT-R14: es. [cig]; una riga senza quella variabile è scartata
    documenti_esclusi: list[str] = []
    ripiego: list[VoceRipiego] = []
    finalita: str | None = None
    fonte: dict[str, str] | None = None

    @field_validator("documenti_richiesti")
    @classmethod
    def _documenti(cls, v):
        for d in v:
            try:
                nomi = _segnaposto(d)
            except ValueError as e:
                raise ValueError(f"segnaposto non valido in «{d}»: {e}") from e
            for n in nomi:
                if not n.isidentifier():
                    raise ValueError(f"segnaposto non valido in «{d}»: {{{n}}}")
        return v

    @field_validator("variabili_obbligatorie")
    @classmethod
    def _nomi(cls, v):
        for n in v:
            if not n.isidentifier():
                raise ValueError(f"nome di variabile non valido: {n!r}")
        return v

    @field_validator("ripiego")
    @classmethod
    def _motivi_unici(cls, v):
        motivi = [x.motivo for x in v]
        if len(set(motivi)) != len(motivi):
            raise ValueError("un motivo ostativo compare più volte nel ripiego")
        return v


def _errore(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(x) for x in err['loc']) or 'documento'}: {err['msg']}" for err in e.errors())


def valida(d: dict) -> dict:
    """Documento canonico (senza ``versione`` e ``sha256``, senza campi vuoti facoltativi)."""
    if not isinstance(d, dict):
        raise CategoriaNonValida("una categoria è un oggetto con chiavi e valori")
    try:
        m = Categoria.model_validate(d)
    except ValidationError as e:
        raise CategoriaNonValida(f"{d.get('codice', '?')}: {_errore(e)}") from e
    return m.model_dump(mode="json", exclude={"versione", "sha256"}, exclude_none=True)


def impronta(dati: dict) -> str:
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def leggi(testo: str | bytes) -> list[dict]:
    """YAML o JSON (JSON è YAML): un oggetto, un elenco, o ``{categorie: [...]}``; più documenti YAML con ``---``."""
    if isinstance(testo, bytes):
        try:
            testo = testo.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise CategoriaNonValida("il file non è in UTF-8") from e
    try:
        documenti = [x for x in yaml.safe_load_all(testo) if x is not None]
    except yaml.YAMLError as e:
        raise CategoriaNonValida(f"YAML o JSON non leggibile: {e}") from e
    uscita = []
    for x in documenti:
        if isinstance(x, dict) and "categorie" in x and "codice" not in x:
            x = x["categorie"]
        uscita += x if isinstance(x, list) else [x]
    if not uscita:
        raise CategoriaNonValida("nessuna categoria nel file")
    return uscita


# ---------------------------------------------------------------- registro e versioni

def puo_modificare(cat: CategoriaRichiesta, utente) -> bool:
    """CAT-R05: aggiunge versioni chi ha creato la categoria o un amministratore."""
    if utente is None:
        return True  # sistema o CLI locale senza utente (stesso confine di fiducia di 09)
    return cat.creata_da_id in (None, utente.id) or RuoloUtente.objects.filter(
        utente=utente, ruolo="amministratore").exists()


def salva(d: dict, *, utente=None, attore: str = "sistema") -> tuple[CategoriaRichiestaVersione, bool]:
    """Valida e registra: stesso contenuto dell'ultima versione = nessuna versione nuova (idempotente)."""
    dati = valida(d)
    sha = impronta(dati)
    ora = datetime.now(timezone.utc)
    with transaction.atomic():
        cat, _ = CategoriaRichiesta.objects.get_or_create(codice=dati["codice"],
                                                          defaults={"creata_da": utente, "creata_il": ora})
        ultima = cat.versioni.order_by("-versione").first()
        if ultima is not None and ultima.sha256 == sha:
            return ultima, False
        if ultima is not None and not puo_modificare(cat, utente):
            raise PermissionError(f"categoria {cat.codice}: nuove versioni solo da chi l'ha creata o da un "
                                  "amministratore (CAT-R05)")
        cv = CategoriaRichiestaVersione.objects.create(categoria=cat, versione=(ultima.versione + 1) if ultima else 1,
                                                       dati=dati, sha256=sha, creata_da=utente, creata_il=ora)
        eventi.scrivi("categoria.versione_creata", attore=attore,
                      dati={"codice": cat.codice, "versione": cv.versione, "sha256": sha})
    return cv, True


def importa(testo: str | bytes, *, utente=None, attore: str = "sistema") -> list[dict]:
    """Tutto o niente: un errore in una categoria non registra le altre."""
    voci = leggi(testo)
    for d in voci:  # prima si valida tutto, poi si scrive
        valida(d)
    with transaction.atomic():
        esito = []
        for d in voci:
            cv, nuova = salva(d, utente=utente, attore=attore)
            esito.append({"codice": cv.categoria.codice, "versione": cv.versione, "sha256": cv.sha256,
                          "nuova_versione": nuova})
    return esito


def trova(rif: str) -> CategoriaRichiestaVersione:
    """``codice`` (ultima versione) o ``codice@n``."""
    codice, _, n = str(rif).strip().partition("@")
    q = CategoriaRichiestaVersione.objects.select_related("categoria").filter(categoria__codice=codice)
    if n:
        if not n.isdigit():
            raise CategoriaNonValida(f"versione non valida: {rif}")
        q = q.filter(versione=int(n))
    cv = q.order_by("-versione").first()
    if cv is None:
        raise CategoriaNonValida(f"categoria di richiesta non trovata: {rif}")
    return cv


def documento(cv: CategoriaRichiestaVersione) -> dict:
    """Documento da esportare: formato, codice, versione e sha256 in testa, poi i dati."""
    d = dict(cv.dati)
    return {"formato": d.pop("formato", FORMATO), "codice": d.pop("codice"), "versione": cv.versione,
            "sha256": cv.sha256, **d}


def esporta(cv: CategoriaRichiestaVersione, formato: str = "yaml") -> str:
    d = documento(cv)
    if formato == "json":
        return json.dumps(d, ensure_ascii=False, indent=2) + "\n"
    if formato != "yaml":
        raise CategoriaNonValida(f"formato non previsto: {formato} (yaml o json)")
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=110)


def elenco() -> list[dict]:
    uscita = []
    for c in CategoriaRichiesta.objects.order_by("codice"):
        cv = c.versioni.order_by("-versione").first()
        if cv is not None:
            uscita.append({"codice": c.codice, "versione": cv.versione, "nome": cv.dati["nome"],
                           "tipo_accesso": cv.dati.get("tipo_accesso", "generalizzato"), "sha256": cv.sha256,
                           "versioni": c.versioni.count()})
    return uscita


# ---------------------------------------------------------------- variabili di pratica

def lista(v) -> list[str]:
    """Voce di elenco da riga di campagna: elenco, oppure testo con le voci separate da «;»."""
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(";") if x.strip()]
    if isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v):
        return [x.strip() for x in v if x.strip()]
    raise CategoriaNonValida(f"atteso un elenco di testi, non {v!r}")


def ripiego_di(var: dict) -> list[dict]:
    """Ripiego normalizzato (CAT-R12): elenco strutturato; un testo libero (anche ``ripiego_motivi_ostativi``,
    come lo passa analisi-spesa-ict) vale per qualsiasi motivo."""
    r = var.get("ripiego")
    if r in (None, "", []):
        r = var.get("ripiego_motivi_ostativi")
    if r in (None, "", []):
        return []
    if isinstance(r, str):
        return [{"motivo": "qualsiasi", "serve": [r.strip()], "rinuncia": []}]
    if not isinstance(r, list):
        raise CategoriaNonValida(f"ripiego: atteso un elenco o un testo, non {type(r).__name__}")
    try:
        voci = [VoceRipiego.model_validate(x).model_dump(exclude_none=True) for x in r]
    except ValidationError as e:
        raise CategoriaNonValida(f"ripiego: {_errore(e)}") from e
    return voci


def ripiego_per_testo(voci: list[dict]) -> list[dict]:
    """Voci con etichetta e base normativa (predefinita dal motivo) per il template."""
    return [{**v, "etichetta": MOTIVI_RIPIEGO[v["motivo"]][0], "base": v.get("base") or MOTIVI_RIPIEGO[v["motivo"]][1]}
            for v in voci]


def variabili_base(cv: CategoriaRichiestaVersione) -> dict:
    """Variabili che la categoria porta in ogni pratica della campagna (sotto quelle comuni e di riga)."""
    d = cv.dati
    base = {"categoria": {"codice": cv.categoria.codice, "versione": cv.versione, "sha256": cv.sha256,
                          "nome": d["nome"]},
            "documenti_esclusi": list(d.get("documenti_esclusi", [])), "ripiego": list(d.get("ripiego", []))}
    for k in ("finalita", "periodo"):
        if d.get(k):
            base[k] = d[k]
    return base


def componi_documenti(cv: CategoriaRichiestaVersione, valori: dict) -> list[str]:
    """Documenti della categoria con i segnaposto riempiti dalle variabili della riga (elenco → «a, b»)."""
    piatti = {k: ", ".join(map(str, v)) if isinstance(v, (list, tuple)) else v for k, v in valori.items()}
    assenti = [n for n in cv.dati.get("variabili_obbligatorie", []) if piatti.get(n) in (None, "")]
    if assenti:  # CAT-R14
        raise CategoriaNonValida(f"manca la variabile {', '.join(assenti)} (variabili_obbligatorie della categoria)")
    uscita = []
    for d in cv.dati["documenti_richiesti"]:
        mancanti = [n for n in _segnaposto(d) if piatti.get(n) in (None, "")]
        if mancanti:
            raise CategoriaNonValida(f"manca la variabile {', '.join(mancanti)} per «{d}»")
        uscita.append(d.format(**piatti))
    return uscita


def normalizza_riga(var: dict) -> dict:
    """Valida e normalizza le voci di categoria di una riga (CAT-R11/R12): errori come CategoriaNonValida."""
    v = dict(var)
    if "documenti_esclusi" in v:
        v["documenti_esclusi"] = lista(v["documenti_esclusi"])
    if v.get("ripiego") not in (None, "", []) or v.get("ripiego_motivi_ostativi") not in (None, ""):
        v["ripiego"] = ripiego_di(v)
        v.pop("ripiego_motivi_ostativi", None)
    return v
