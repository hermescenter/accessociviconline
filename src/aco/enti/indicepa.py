# SPDX-License-Identifier: AGPL-3.0-or-later
"""Import degli enti da IndicePA (spec 06 § 2, ENT-R01..R06).

I nomi delle colonne sono [da verificare] su un file reale (ENT-R04c, che chiede
config/campi_ipa.yaml con lo sha256 del file): fino ad allora si possono
sovrascrivere con ACO_IPA_CAMPI (JSON) senza toccare il codice.
"""
import csv
from collections import Counter
import io
import json
import logging
import os
from datetime import timedelta
from pathlib import Path

import httpx
from django.db import transaction
from django.utils import timezone

from .categorie_ipa import codice as codice_categoria
from .models import Ente, EnteStorico, ImportFonte

log = logging.getLogger(__name__)

# URL predefinito del CSV enti sul portale open data IndicePA [da verificare]
URL_PREDEFINITO = "https://indicepa.gov.it/ipa-dati/datastore/dump/d09adf99-dc10-4349-8c53-27b1e5aa97b6?format=csv"
USER_AGENT = "accessociviconline/0.1 (+https://github.com/hermescenter/accessociviconline)"
MAX_BYTE = 200 * 1024 * 1024  # un dump IPA è di qualche decina di MB
IMPORT_BLOCCATO_PER = timedelta(hours=2)  # un «in_corso» più vecchio si considera morto

CAMPI_PREDEFINITI = {
    "codice_ipa": "Codice_IPA",
    "denominazione": "Denominazione_ente",
    "codice_fiscale": "Codice_fiscale_ente",
    "categoria_ipa": "Codice_Categoria",
    "regione": "Regione",
    "provincia": "Sigla_provincia",
    "comune_istat": "Codice_comune_ISTAT",
    "sito_url": "Sito_istituzionale",
    "mail": "Mail1",
    "mail_tipo": "Tipo_Mail1",
}
# Tracciato del file «amministrazioni.txt» (TSV) del portale open data IndicePA, verificato il 2/12/2026 sul
# file del mirror di analisi-spesa-ict (sha256 in 06 § 2): si riconosce da solo se manca Codice_IPA.
CAMPI_AMMINISTRAZIONI_TXT = {
    "codice_ipa": "cod_amm",
    "denominazione": "des_amm",
    "codice_fiscale": "cf",
    "categoria_ipa": None,  # in parole (tipologia_istat + tipologia_amm): codice da categorie_ipa.py (#13)
    "regione": "Regione",
    "provincia": "Provincia",
    "comune_istat": None,  # il file ha solo il nome del comune: campo non aggiornato
    "sito_url": "sito_istituzionale",
    "mail": "mail1",
    "mail_tipo": "tipo_mail1",
}
# Campi il cui cambio finisce in ente_storico (ENT-R03)
CAMPI_STORICI = ["denominazione", "codice_fiscale", "categoria_ipa", "regione", "provincia", "comune_istat",
                 "sito_url", "pec_istituzionale", "pec_tipo"]
# Categorie IPA di regioni, province, comuni e città metropolitane (codici da «categorie-enti.xlsx», #13).
# Tolto L35: è la Camera di commercio, non un ente locale.
CATEGORIE_LOCALI = {"L4", "L5", "L6", "L45"}


class ErroreImport(RuntimeError):
    pass


class _Annullato(Exception):
    pass


def campi() -> dict:
    extra = os.environ.get("ACO_IPA_CAMPI")
    return {**CAMPI_PREDEFINITI, **(json.loads(extra) if extra else {})}


def max_spariti() -> float:
    """Soglia ENT-R03b dal parametro di istanza ipa_max_spariti (per mille)."""
    from aco.core.models import ParametroIstanza

    p = ParametroIstanza.objects.filter(nome="ipa_max_spariti").first()
    return (p.valore if p else 20) / 1000


def archivia(contenuto: bytes, nome: str | None = None) -> str:
    """Salva l'originale nell'archivio content-addressed comune; restituisce lo sha256."""
    from aco.core import archivio

    return archivio.salva(contenuto, tipo_mime="text/csv", nome_origine=nome).sha256


def scarica(sorgente: str) -> bytes:
    """URL http(s) oppure percorso di file locale (test/offline). Errori -> ErroreImport."""
    if not sorgente.startswith(("http://", "https://")):
        return Path(sorgente).read_bytes()
    try:
        with httpx.Client(transport=httpx.HTTPTransport(retries=3), timeout=120,
                          follow_redirects=True, headers={"User-Agent": USER_AGENT}) as c:
            with c.stream("GET", sorgente) as r:
                r.raise_for_status()
                if "html" in r.headers.get("content-type", "").lower():
                    raise ErroreImport(f"risposta HTML invece di CSV ({r.headers['content-type']})")
                parti, n = [], 0
                for pezzo in r.iter_bytes():
                    n += len(pezzo)
                    if n > MAX_BYTE:
                        raise ErroreImport(f"file oltre {MAX_BYTE} byte")
                    parti.append(pezzo)
                return b"".join(parti)
    except httpx.HTTPError as e:
        raise ErroreImport(f"scaricamento fallito da {sorgente}: {e}") from e


def _dialetto(testo: str):
    delim = os.environ.get("ACO_IPA_DELIMITATORE")
    if delim:
        return {"delimiter": delim}
    try:
        return {"dialect": csv.Sniffer().sniff(testo[:4096], delimiters=",;\t")}
    except csv.Error:
        return {"delimiter": ","}  # ripiego: il formato open data IPA usa la virgola [da verificare]


def leggi_righe(contenuto: bytes, non_riconosciute: Counter | None = None) -> tuple[list[dict], int]:
    """Restituisce (righe deduplicate per codice, numero di duplicati scartati).

    Se passato, `non_riconosciute` conta le coppie (tipologia_istat, tipologia_amm) del TSV senza categoria."""
    testo = contenuto.decode("utf-8-sig")
    m = campi()
    lettore = csv.DictReader(io.StringIO(testo), **_dialetto(testo))
    if m["codice_ipa"] not in (lettore.fieldnames or []) and "cod_amm" in (lettore.fieldnames or []) \
            and not os.environ.get("ACO_IPA_CAMPI"):
        m = CAMPI_AMMINISTRAZIONI_TXT
    if m["codice_ipa"] not in (lettore.fieldnames or []):
        perche = (" (sembra «amministrazioni.txt», ma ACO_IPA_CAMPI impone un altro tracciato)"
                  if "cod_amm" in (lettore.fieldnames or []) else "")
        raise ErroreImport(f"colonna {m['codice_ipa']} assente: file non riconosciuto{perche}")
    tsv = m is CAMPI_AMMINISTRAZIONI_TXT
    righe, duplicati = {}, 0
    for r in lettore:
        # Un campo mappato a None non c'è nella fonte: resta com'è nella tabella (niente storico, niente cancellazione)
        v = {k: (r.get(col) or "").strip() for k, col in m.items() if col is not None}
        if not v["codice_ipa"]:
            continue
        tipo = v.pop("mail_tipo")
        mail = v.pop("mail")
        # ENT-R05b: solo il domicilio digitale principale, se dichiarato PEC
        v["pec_istituzionale"] = mail if tipo.lower() == "pec" else ""
        v["pec_tipo"] = tipo.lower() if mail else ""
        if tsv:  # categoria in parole: se non riconosciuta il campo resta com'è nella tabella
            cat = codice_categoria(r.get("tipologia_istat"), r.get("tipologia_amm"))
            if cat:
                v["categoria_ipa"] = cat
            elif non_riconosciute is not None:
                non_riconosciute[((r.get("tipologia_istat") or "").strip(),
                                  (r.get("tipologia_amm") or "").strip())] += 1
        if "categoria_ipa" in v:
            v["ente_locale_o_regione"] = v["categoria_ipa"] in CATEGORIE_LOCALI
        if v["codice_ipa"] in righe:
            duplicati += 1  # vale la prima occorrenza
            continue
        righe[v["codice_ipa"]] = v
    return list(righe.values()), duplicati


def _inizia(sorgente: str) -> ImportFonte:
    """Crea la riga in_corso; rifiuta se un altro import è in corso (job + comando manuale)."""
    with transaction.atomic():  # IMMEDIATE: controllo e inserimento sotto lo stesso lock
        recente = ImportFonte.objects.filter(fonte="indicepa", esito="in_corso",
                                             scaricato_il__gte=timezone.now() - IMPORT_BLOCCATO_PER)
        if recente.exists():
            raise ErroreImport("un altro import IndicePA è in corso")
        return ImportFonte.objects.create(fonte="indicepa", url=sorgente)


def importa(sorgente: str | None = None, forza: bool = False) -> ImportFonte:
    sorgente = sorgente or os.environ.get("ACO_IPA_URL", URL_PREDEFINITO)
    imp = _inizia(sorgente)
    try:
        contenuto = scarica(sorgente)
        imp.sha256 = archivia(contenuto, Path(sorgente).name if "://" not in sorgente
                              else sorgente.rsplit("/", 1)[-1])
        ultimo = ImportFonte.objects.filter(fonte="indicepa", esito="ok").order_by("-id").first()
        if ultimo and ultimo.sha256 == imp.sha256 and not forza:  # ENT-R06
            imp.esito = "invariato"
            imp.save()
            return imp
        ignote = Counter()
        righe, duplicati = leggi_righe(contenuto, ignote)
        imp.righe = len(righe)
        note = []
        if duplicati:
            note.append(f"{duplicati} righe con codice_ipa ripetuto ignorate (vale la prima)")
        if ignote:  # #13: la mancata copertura della tabella delle categorie deve vedersi
            elenco = "; ".join(f"«{n}» / «{t}»: {k}" for (n, t), k in ignote.most_common(10))
            note.append(f"{sum(ignote.values())} righe con categoria non riconosciuta (categoria precedente "
                        f"mantenuta): {elenco}")
            log.warning("AVVISO AMMINISTRATORE: import IndicePA %s: %s", imp.id, note[-1])
        imp.nota = " | ".join(note)
        with transaction.atomic():
            _applica(righe, imp)
    except _Annullato as e:
        imp.esito, imp.nota = "annullato", str(e)
        imp.save()
        # ENT-R03b: avviso all'amministratore (per ora nel log; notifiche in M2)
        log.warning("AVVISO AMMINISTRATORE: import IndicePA %s annullato: %s", imp.id, e)
        return imp
    except Exception as e:
        imp.esito, imp.nota = "errore", f"{type(e).__name__}: {e}"
        imp.save()
        log.error("Import IndicePA %s fallito: %s", imp.id, imp.nota)
        raise
    imp.esito = "ok"
    imp.save()
    return imp


def _applica(righe: list[dict], imp: ImportFonte) -> None:
    ora = timezone.now()
    # Tutti gli enti con quel codice, di qualunque fonte: codice_ipa è unico su tutta la tabella
    esistenti = {e.codice_ipa: e for e in Ente.objects.all()}
    n_attivi = sum(1 for e in esistenti.values() if e.fonte == "indicepa" and e.cessato_il is None)
    visti = set()
    for v in righe:
        cod = v.pop("codice_ipa")
        visti.add(cod)
        e = esistenti.get(cod)
        if e is None:
            esistenti[cod] = Ente.objects.create(codice_ipa=cod, fonte="indicepa", aggiornato_da_ipa_il=ora, **v)
            continue
        # Un ente manuale/INI-PEC che compare in IndicePA passa a fonte indicepa (IPA è la fonte primaria)
        cambi = [(c, getattr(e, c) or "", v[c]) for c in CAMPI_STORICI if c in v and (getattr(e, c) or "") != v[c]]
        riattivato = e.cessato_il is not None
        for c, prima, dopo in cambi:
            EnteStorico.objects.create(ente=e, campo=c, valore_prima=prima, valore_dopo=dopo, import_fonte=imp)
            setattr(e, c, dopo)
        if riattivato:
            EnteStorico.objects.create(ente=e, campo="cessato_il", valore_prima=e.cessato_il.isoformat(),
                                       valore_dopo=None, import_fonte=imp)
            e.cessato_il = None
        if e.fonte != "indicepa":
            EnteStorico.objects.create(ente=e, campo="fonte", valore_prima=e.fonte, valore_dopo="indicepa",
                                       import_fonte=imp)
            e.fonte = "indicepa"
        if "ente_locale_o_regione" in v:
            e.ente_locale_o_regione = v["ente_locale_o_regione"]
        elif e.categoria_ipa:  # categoria non riconosciuta nel TSV: il flag segue comunque la categoria tenuta
            e.ente_locale_o_regione = e.categoria_ipa in CATEGORIE_LOCALI
        e.aggiornato_da_ipa_il = ora
        e.save()
    da_ipa = [e for e in esistenti.values() if e.fonte == "indicepa" and e.codice_ipa not in visti]
    spariti = [e for e in da_ipa if e.cessato_il is None]
    if n_attivi and len(spariti) / n_attivi > max_spariti():  # ENT-R03b
        raise _Annullato(f"spariti {len(spariti)} enti su {n_attivi}: import annullato")
    for e in spariti:  # mai cancellati
        e.cessato_il = ora
        e.save(update_fields=["cessato_il"])
        EnteStorico.objects.create(ente=e, campo="cessato_il", valore_prima=None,
                                   valore_dopo=ora.isoformat(), import_fonte=imp)
