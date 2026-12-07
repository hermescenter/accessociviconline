# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schemi di estrazione (spec 20): per campagna o categoria, le DOMANDE che la richiesta pone, i CAMPI che le
risposte devono riempire (tipo, valori ammessi, unità, obbligatorietà, validazione, citazione), la mappatura ai
metadati del consumatore e i KPI da calcolare.

Formato ``aco.schema-estrazione/1`` in YAML o JSON (ANR-R10); ogni cambiamento crea una versione nuova e
immutabile (ANR-R11, trigger ``trg_schema_estrazione_versione_immutabile``), identificata dallo sha256 del JSON
canonico come le categorie di richiesta (17 CAT-R02). Il software, non il modello, valida e normalizza i valori
(ANR-R22). Colla: pydantic valida, PyYAML legge.
"""
import fnmatch
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Any, Literal

import yaml
from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from aco.pratiche.models import SchemaEstrazioneVersione

FORMATO = "aco.schema-estrazione/1"
TIPI = ("testo", "numero", "importo_eur", "data", "booleano", "enum", "cig", "paese", "elenco")
MISURE = ("conteggio", "quota", "somma", "media", "mediana", "rapporto")
UNIVERSI = ("pratiche", "documenti", "valori")


class SchemaNonValido(ValueError):
    pass


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Validazione(_Base):
    min: float | None = None
    max: float | None = None
    regex: str | None = None
    lunghezza_max: int | None = None


class Consumatore(_Base):
    """Dove va il campo nei dati di chi usa l'estrazione: nome del campo e, se serve, mappa dei valori."""
    campo: str
    asse: str | None = None           # es. per l'osservatorio: cloud, giurisdizione, importo, prodotto
    mappa: dict[str, Any] = {}        # valore normalizzato -> valore del consumatore
    nota: str | None = None


class Campo(_Base):
    nome: str = Field(pattern=r"^[a-z][a-z0-9_]{1,59}$")
    etichetta: str | None = None
    descrizione: str = Field(min_length=3)
    tipo: Literal[TIPI]  # type: ignore[valid-type]
    valori: list[str] = []
    sinonimi: dict[str, str] = {}
    unita: str | None = None
    obbligatorio: bool = False
    ripetibile: bool = False
    citazione: Literal["obbligatoria", "facoltativa"] = "obbligatoria"
    validazione: Validazione = Validazione()
    consumatore: Consumatore | None = None

    @model_validator(mode="after")
    def _enum(self):
        if self.tipo == "enum" and not self.valori:
            raise ValueError(f"campo {self.nome}: un enum vuole «valori»")
        ignoti = set(self.sinonimi.values()) - set(self.valori)
        if ignoti:
            raise ValueError(f"campo {self.nome}: sinonimi verso valori non ammessi {sorted(ignoti)}")
        return self


class Domanda(_Base):
    codice: str = Field(pattern=r"^[A-Za-z0-9_-]{1,20}$")
    testo: str = Field(min_length=5)
    voci_richieste: list[int] = []    # numeri delle voci della categoria a cui risponde
    campi: list[str] = Field(min_length=1)


class Kpi(_Base):
    """KPI dichiarativo (ANR-R30): una misura su un universo filtrato, raggruppata, calcolata dal software."""
    codice: str = Field(pattern=r"^[a-z][a-z0-9_]{1,59}$")
    nome: str
    descrizione: str | None = None
    misura: Literal[MISURE]  # type: ignore[valid-type]
    su: Literal[UNIVERSI] = "pratiche"  # type: ignore[valid-type]
    valore: str | None = None          # attributo per somma, media, mediana, rapporto
    divisore: str | None = None        # attributo del denominatore per «rapporto»
    filtro: dict[str, Any] = {}
    numeratore: dict[str, Any] = {}    # per «quota»
    per: list[str] = []
    unita: str | None = None
    frequenza: Literal["giornaliera", "settimanale", "mensile", "a_richiesta"] = "giornaliera"
    calcolato_da: Literal["piattaforma", "consumatore"] = "piattaforma"
    pubblico: bool = True

    @model_validator(mode="after")
    def _coerente(self):
        if self.calcolato_da == "piattaforma":
            if self.misura in ("somma", "media", "mediana", "rapporto") and not self.valore:
                raise ValueError(f"kpi {self.codice}: «{self.misura}» vuole «valore»")
            if self.misura == "rapporto" and not self.divisore:
                raise ValueError(f"kpi {self.codice}: «rapporto» vuole «divisore»")
            if self.misura == "quota" and not self.numeratore:
                raise ValueError(f"kpi {self.codice}: «quota» vuole «numeratore»")
        return self


class ApplicaA(_Base):
    campagne: list[str] = []      # codici di campagna, anche con * (fnmatch)
    categorie: list[str] = []     # codici di categoria di richiesta (17)


class ConsumatoreSchema(_Base):
    nome: str
    url: str | None = None
    versione_mappa: str | None = None
    webhook: list[str] = ["estrazione.completata"]


class Schema(_Base):
    """Documento ``aco.schema-estrazione/1`` (20 § 3). ``versione`` e ``sha256`` si leggono e si ignorano."""
    formato: Literal["aco.schema-estrazione/1"] = FORMATO
    codice: str = Field(pattern=r"^[a-z0-9-]{3,60}$")
    versione: int | None = None
    sha256: str | None = None
    nome: str = Field(min_length=3, max_length=200)
    descrizione: str | None = None
    applica_a: ApplicaA
    soglia_confidenza: float = Field(0.8, ge=0.5, le=1.0)
    consumatore: ConsumatoreSchema | None = None
    domande: list[Domanda] = Field(min_length=1)
    campi: list[Campo] = Field(min_length=1)
    kpi: list[Kpi] = []
    fonte: dict[str, str] | None = None

    @model_validator(mode="after")
    def _riferimenti(self):
        nomi = [c.nome for c in self.campi]
        if len(set(nomi)) != len(nomi):
            raise ValueError("nomi di campo ripetuti")
        for q in self.domande:
            if ignoti := set(q.campi) - set(nomi):
                raise ValueError(f"domanda {q.codice}: campi non dichiarati {sorted(ignoti)}")
        codici = [k.codice for k in self.kpi]
        if len(set(codici)) != len(codici):
            raise ValueError("codici di KPI ripetuti")
        if not (self.applica_a.campagne or self.applica_a.categorie):
            raise ValueError("applica_a: indica almeno una campagna o una categoria")
        return self


def valida(d: dict) -> dict:
    try:
        s = Schema.model_validate(d)
    except ValidationError as e:
        raise SchemaNonValido("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:8])) from e
    return s.model_dump(exclude={"versione", "sha256"}, exclude_none=True)


def impronta(dati: dict) -> str:
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def leggi(testo: str | bytes) -> list[dict]:
    if isinstance(testo, bytes):
        testo = testo.decode("utf-8")
    try:
        docs = [d for d in yaml.safe_load_all(testo) if d is not None]
    except yaml.YAMLError as e:
        raise SchemaNonValido(f"YAML o JSON non leggibile: {e}") from e
    if len(docs) == 1 and isinstance(docs[0], dict) and "schemi" in docs[0]:
        docs = docs[0]["schemi"]
    elif len(docs) == 1 and isinstance(docs[0], list):
        docs = docs[0]
    return docs


def salva(d: dict, *, utente=None) -> tuple[SchemaEstrazioneVersione, bool]:
    dati = valida(d)
    sha = impronta(dati)
    with transaction.atomic():
        ultima = SchemaEstrazioneVersione.objects.filter(codice=dati["codice"]).order_by("-versione").first()
        if ultima and ultima.sha256 == sha:
            return ultima, False
        v = SchemaEstrazioneVersione.objects.create(codice=dati["codice"], versione=(ultima.versione + 1) if ultima else 1,
                                                    dati=dati, sha256=sha, creata_da=utente,
                                                    creata_il=datetime.now(timezone.utc))
    return v, True


def importa(testo: str | bytes, *, utente=None) -> list[dict]:
    """Tutto o niente (come 17 CAT-R06): un errore non registra nessuno schema."""
    docs = leggi(testo)
    for d in docs:
        valida(d)
    with transaction.atomic():
        esiti = []
        for d in docs:
            v, nuova = salva(d, utente=utente)
            esiti.append({"codice": v.codice, "versione": v.versione, "sha256": v.sha256, "nuova_versione": nuova})
    return esiti


def trova(rif: str) -> SchemaEstrazioneVersione:
    codice, _, n = rif.partition("@")
    q = SchemaEstrazioneVersione.objects.filter(codice=codice)
    v = q.filter(versione=int(n)).first() if n.isdigit() else q.order_by("-versione").first()
    if v is None:
        raise SchemaNonValido(f"schema di estrazione non trovato: {rif}")
    return v


def documento(v: SchemaEstrazioneVersione) -> dict:
    return {"formato": FORMATO, "codice": v.codice, "versione": v.versione, "sha256": v.sha256,
            **{k: x for k, x in v.dati.items() if k not in ("formato", "codice")}}


def elenco() -> list[dict]:
    uscita = {}
    for v in SchemaEstrazioneVersione.objects.order_by("codice", "versione"):
        uscita[v.codice] = {"codice": v.codice, "versione": v.versione, "sha256": v.sha256, "nome": v.dati["nome"],
                            "applica_a": v.dati["applica_a"]}
    return list(uscita.values())


def per_campagna(c) -> SchemaEstrazioneVersione | None:
    """Ultima versione dello schema che si applica alla campagna: prima per codice, poi per categoria (ANR-R12)."""
    if c is None:
        return None
    ultime = {}
    for v in SchemaEstrazioneVersione.objects.order_by("codice", "versione"):
        ultime[v.codice] = v
    per_cod = [v for v in ultime.values() if any(fnmatch.fnmatchcase(c.codice, g) for g in v.dati["applica_a"].get("campagne", []))]
    if per_cod:
        return sorted(per_cod, key=lambda v: v.codice)[0]
    cat = c.categoria_versione.categoria.codice if c.categoria_versione_id else None
    per_cat = [v for v in ultime.values() if cat and cat in v.dati["applica_a"].get("categorie", [])]
    return sorted(per_cat, key=lambda v: v.codice)[0] if per_cat else None


# ---------------------------------------------------------------- normalizzazione dei valori (ANR-R22)

_MESI = {m: i for i, m in enumerate(("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                     "settembre", "ottobre", "novembre", "dicembre"), 1)}
PAESI = {"italia": "IT", "irlanda": "IE", "germania": "DE", "francia": "FR", "paesi bassi": "NL", "olanda": "NL",
         "belgio": "BE", "spagna": "ES", "svezia": "SE", "finlandia": "FI", "austria": "AT", "polonia": "PL",
         "lussemburgo": "LU", "danimarca": "DK", "portogallo": "PT", "svizzera": "CH", "regno unito": "GB",
         "stati uniti": "US", "usa": "US", "india": "IN", "giappone": "JP", "cina": "CN", "canada": "CA"}
UE = {"IT", "IE", "DE", "FR", "NL", "BE", "ES", "SE", "FI", "AT", "PL", "LU", "DK", "PT", "CZ", "SK", "SI", "HR", "HU",
      "RO", "BG", "GR", "CY", "MT", "LT", "LV", "EE"}


def chiave(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t).lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def numero(v) -> float:
    """«1.234,56 €», «1234.56», «€ 30,5», «12 mila» → float. Solleva ValueError se non è un numero."""
    if isinstance(v, bool):
        raise ValueError("booleano, non numero")
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).lower().replace("€", "").replace("euro", "").replace("eur", "").replace(" ", " ").strip()
    molt = 1.0
    if re.search(r"\bmila\b", t):
        molt, t = 1000.0, re.sub(r"\bmila\b", "", t)
    elif re.search(r"\bmilion[ei]\b|\bmln\b", t):
        molt, t = 1_000_000.0, re.sub(r"\bmilion[ei]\b|\bmln\b", "", t)
    t = re.sub(r"[^\d,.\-]", "", t)
    if not re.search(r"\d", t):
        raise ValueError(f"non è un numero: {v!r}")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    return float(t) * molt


def data(v) -> str:
    t = chiave(v)
    if m := re.fullmatch(r"(\d{4}) (\d{1,2}) (\d{1,2})", t):
        a, me, g = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2}) (\d{1,2}) (\d{2,4})", t):
        g, me, a = map(int, m.groups())
        a += 2000 if a < 100 else 0
    elif m := re.fullmatch(r"(\d{1,2}) ([a-z]+) (\d{4})", t):
        g, a = int(m.group(1)), int(m.group(3))
        me = _MESI.get(m.group(2))
        if me is None:
            raise ValueError(f"mese non riconosciuto: {v!r}")
    else:
        raise ValueError(f"data non riconosciuta: {v!r}")
    return date(a, me, g).isoformat()  # ValueError se impossibile


def normalizza_valore(c: dict, v) -> Any:
    """Valore normalizzato secondo il tipo del campo; ValueError con il motivo se non è valido (ANR-R22)."""
    tipo, val = c["tipo"], c.get("validazione") or {}
    if v is None or (isinstance(v, str) and not v.strip()):
        raise ValueError("valore vuoto")
    if tipo == "testo":
        x = re.sub(r"\s+", " ", str(v)).strip()
        if val.get("lunghezza_max") and len(x) > val["lunghezza_max"]:
            raise ValueError(f"più lungo di {val['lunghezza_max']} caratteri")
    elif tipo in ("numero", "importo_eur"):
        x = numero(v)
        x = round(x, 2) if tipo == "importo_eur" else x
        if val.get("min") is not None and x < val["min"]:
            raise ValueError(f"sotto il minimo {val['min']}")
        if val.get("max") is not None and x > val["max"]:
            raise ValueError(f"sopra il massimo {val['max']}")
    elif tipo == "data":
        x = data(v)
    elif tipo == "booleano":
        k = chiave(v) if not isinstance(v, bool) else ("si" if v else "no")
        if k in ("si", "s", "true", "vero", "yes", "1", "presente", "ricevuto"):
            x = True
        elif k in ("no", "n", "false", "falso", "0", "assente", "non ricevuto"):
            x = False
        else:
            raise ValueError(f"non è sì/no: {v!r}")
    elif tipo == "enum":
        k = chiave(v)
        ammessi = {chiave(a): a for a in c["valori"]}
        sin = {chiave(a): b for a, b in (c.get("sinonimi") or {}).items()}
        x = ammessi.get(k) or sin.get(k)
        if x is None:
            raise ValueError(f"valore non ammesso {v!r} (ammessi: {', '.join(c['valori'])})")
    elif tipo == "cig":
        x = re.sub(r"\s+", "", str(v)).upper()
        if not re.fullmatch(r"[0-9A-Z]{10}", x):
            raise ValueError(f"CIG non valido: {v!r}")
    elif tipo == "paese":
        k = chiave(v)
        x = k.upper() if re.fullmatch(r"[a-z]{2}", k) else PAESI.get(k)
        if x is None:
            raise ValueError(f"paese non riconosciuto: {v!r}")
    elif tipo == "elenco":
        x = [re.sub(r"\s+", " ", str(e)).strip() for e in (v if isinstance(v, list) else re.split(r"[;,\n]", str(v)))]
        x = [e for e in x if e]
        if not x:
            raise ValueError("elenco vuoto")
    else:  # pragma: no cover — Literal lo impedisce
        raise ValueError(f"tipo sconosciuto {tipo}")
    if val.get("regex") and tipo in ("testo", "cig") and not re.fullmatch(val["regex"], str(x)):
        raise ValueError(f"non rispetta {val['regex']}")
    return x


def mappa_consumatore(c: dict, x) -> dict | None:
    """Il valore come lo vuole il consumatore (campo, asse, valore mappato se c'è una mappa)."""
    k = c.get("consumatore")
    if not k:
        return None
    m = k.get("mappa") or {}
    chiave_m = str(x).lower() if isinstance(x, bool) else str(x)
    return {"campo": k["campo"], "asse": k.get("asse"),
            "valore": m.get(chiave_m, m.get("*", x)) if m else x}
