# SPDX-License-Identifier: AGPL-3.0-or-later
"""Campagne (04): creazione, righe da elenco enti, prova a secco, approvazione, avvio, giro, sospensioni.

Stati di 01 (`campagna.stato`): bozza → prova_a_secco → approvata → in_invio ⇄ sospesa → completata.
Gli invii li fa sempre il trasporto PEC di M2 (slot e limiti per casella): qui si decide solo
**quando** una pratica della campagna entra in coda (scaglionamento, 04 § 4-6).
"""
import csv
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Max

from aco.campagne import categorie as cat_mod
from aco.core import archivio, eventi
from aco.core.models import Evento, ParametroIstanza
from aco.enti.models import Ente
from aco.pec import pool
from aco.pec.finestra import FINESTRA_ISTANZA, giorno_roma, giorno_utile, in_finestra, normalizza, quota_giro
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import ragionevolezza, seguiti
from aco.pratiche.models import (Campagna, CampagnaCasella, CampagnaRiga, Interpretazione, MessaggioPec, Pratica,
                                 Revisione, SlotInvio)
from aco.pratiche.servizi import crea_pratica

RAMPA = (50, 200, 500)  # SCH-R20: invii al giorno per settimana 1, 2, dalla 3
MAX_DOCUMENTI = 5  # CAM-R04, LIM-04: al massimo 5 TIPI di documento per richiesta (non 5 contratti)
MAX_CIG = 10  # CAM-R04b, LIM-04b: al massimo 10 contratti (CIG) dello stesso ente per richiesta
VALIDITA_PROVA = timedelta(days=7)  # CAM-R12
MOTIVI_IRRAGIONEVOLEZZA = {"richiesta_massiva", "richiesta_generica"}  # 03 WF-R45 (T17c), 04 SCH-R40


class CampagnaNonAmmessa(Exception):
    pass


def _n_giorni() -> int:
    p = ParametroIstanza.objects.filter(nome="giorni_fra_richieste_per_ente").first()
    return p.valore if p else 7


INVII_GIORNO_DOMINIO = 0  # LIM-05 disattivo di default: 0 = nessun limite per dominio PEC (decisione di Fabio del 2/12/2026)


def _invii_giorno_dominio() -> int | None:
    """LIM-05: limite per dominio PEC destinatario, disattivo di default (``INVII_GIORNO_DOMINIO`` = 0, None =
    nessun limite; decisione di Fabio del 2/12/2026: il limite vale per ente, non per gestore o dominio PEC).
    Un'istanza lo accende con un valore positivo nella riga ``invii_giorno_dominio`` di ``parametro_istanza``
    (0 lo lascia spento); una campagna può accenderlo o stringerlo, mai allargarlo (CAM-R05)."""
    p = ParametroIstanza.objects.filter(nome="invii_giorno_dominio").first()
    v = INVII_GIORNO_DOMINIO if p is None else p.valore
    return v if v > 0 else None


# CAM-R04c / CAM-R04d (decisione di Fabio del 2/12/2026): prima richiesta singola, poi le aggregate a distanza di N giorni.
LIMITI_SI_NO = ("richiesta_singola", "prima_richiesta_singola")


def limiti_istanza() -> dict:
    return {"giorni_fra_richieste_per_ente": _n_giorni(), "invii_giorno_campagna": RAMPA[-1],
            "invii_giorno_dominio": _invii_giorno_dominio(), "soglia_irragionevolezza": 0.02,
            "tipi_documento_per_richiesta": MAX_DOCUMENTI, "cig_per_richiesta": MAX_CIG,
            "richiesta_singola": False, "prima_richiesta_singola": False,
            "finestra_oraria": list(FINESTRA_ISTANZA)}  # LIM-07: 0-24 dal 2/12/2026 (D-27)


def valida_limiti(limiti: dict | None) -> dict:
    """CAM-R05: i limiti di campagna possono solo essere più restrittivi di quelli di istanza. Se l'istanza
    non ha un limite (None, come ``invii_giorno_dominio`` di default) ogni valore positivo è più stretto e
    None lo lascia spento."""
    base = limiti_istanza()
    limiti = dict(limiti or {})
    ignoti = set(limiti) - set(base)
    if ignoti:
        raise CampagnaNonAmmessa(f"limiti sconosciuti: {sorted(ignoti)}")
    for k in LIMITI_SI_NO:  # sì/no: «sì» è sempre più stretto del default «no» (CAM-R05)
        if k in limiti and not isinstance(limiti[k], bool):
            raise CampagnaNonAmmessa(f"limite {k}: atteso true o false, non {limiti[k]!r}")
    if limiti.get("richiesta_singola") and limiti.get("prima_richiesta_singola"):
        raise CampagnaNonAmmessa("richiesta_singola e prima_richiesta_singola insieme: la campagna aspetterebbe se stessa "
                                 "(CAM-R04d)")
    if "finestra_oraria" in limiti:  # LIM-07 (D-27): [inizio, fine] dentro quella dell'istanza
        f = limiti["finestra_oraria"]
        try:
            if isinstance(f, (str, bytes)) or len(f) != 2 or any(isinstance(x, bool) or int(x) != x for x in f):
                raise ValueError
            ini, fin = normalizza(f)
        except (TypeError, ValueError) as e:
            raise CampagnaNonAmmessa(f"finestra_oraria: attesa [inizio, fine] in ore intere 0-24, non {f!r}") from e
        if ini < base["finestra_oraria"][0] or fin > base["finestra_oraria"][1]:
            raise CampagnaNonAmmessa(f"finestra_oraria {f} più larga di quella d'istanza {base['finestra_oraria']} "
                                     "(CAM-R05)")
        limiti["finestra_oraria"] = [ini, fin]
    for k, v in limiti.items():
        if k in LIMITI_SI_NO or k == "finestra_oraria" or (v is None and base[k] is None):
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise CampagnaNonAmmessa(f"limite {k}: atteso un numero, non {v!r}")
        if base[k] is None:
            piu_stretto = v > 0
        else:
            piu_stretto = v >= base[k] if k == "giorni_fra_richieste_per_ente" else 0 < v <= base[k]
        if not piu_stretto:
            raise CampagnaNonAmmessa(f"limite {k}={v} più largo del valore d'istanza {base[k]} (CAM-R05)")
    return {**base, **limiti}


def _ev(tipo, c, *, attore="sistema", dati=None, **kw):
    return eventi.scrivi(tipo, attore=attore, dati={"campagna": c.codice, **(dati or {})}, campagna_id=c.id,
                         pubblico=c.pubblica, **kw)


def tipo_accesso(c: Campagna) -> str:
    return "semplice" if c.template_versione.template.tipo == "richiesta_semplice" else "generalizzato"


# ---------------------------------------------------------------- creazione

def categoria_della(rif, tipo: str | None):
    """17 CAT-R10: ``codice`` o ``codice@n`` (o la versione già risolta); il tipo di accesso deve coincidere."""
    if rif in (None, ""):
        return None
    try:
        cv = rif if isinstance(rif, cat_mod.CategoriaRichiestaVersione) else cat_mod.trova(rif)
    except cat_mod.CategoriaNonValida as e:
        raise CampagnaNonAmmessa(str(e)) from e
    if tipo and cv.dati.get("tipo_accesso", "generalizzato") != tipo:
        raise CampagnaNonAmmessa(f"la categoria {cv.categoria.codice} è per l'accesso "
                                 f"{cv.dati.get('tipo_accesso')}, la campagna per l'accesso {tipo}")
    return cv


def _casella_del(richiedente, rif, *, ruolo: str):
    """Casella del richiedente per id o indirizzo, adatta al ruolo (``invio`` o ``ricezione``, 02 PEC-R03f)."""
    from aco.pratiche.models import CasellaPec

    if isinstance(rif, CasellaPec):
        cas = rif
        if cas.richiedente_id != richiedente.id:
            raise CampagnaNonAmmessa("la casella non appartiene al richiedente")
    else:
        q, v = richiedente.caselle.all(), str(rif)
        cas = (q.filter(indirizzo__iexact=v) if "@" in v else q.filter(id=int(v)) if v.isdigit() else q.none()).first()
        if cas is None:
            raise CampagnaNonAmmessa(f"casella PEC non trovata fra quelle del richiedente: {v}")
    if cas.stato == "dismessa":
        raise CampagnaNonAmmessa(f"casella dismessa: {cas.indirizzo}")
    if ruolo == "invio" and not cas.invia:
        raise CampagnaNonAmmessa(f"la casella {cas.indirizzo} ha ruolo «{cas.ruolo}»: non invia (PEC-R03f)")
    if ruolo == "ricezione" and not cas.riceve:
        raise CampagnaNonAmmessa(f"la casella {cas.indirizzo} ha ruolo «{cas.ruolo}»: non riceve (PEC-R03f)")
    return cas


def _imposta_pool(c: Campagna, altre) -> list[str]:
    """CAM-R03b: caselle di invio in più (la principale è ``campagna.casella``)."""
    altre = [_casella_del(c.richiedente, x, ruolo="invio") for x in (altre or [])]
    ids = [x.id for x in altre if x.id != c.casella_id]
    c.pool.exclude(casella_id__in=ids).delete()
    ora = datetime.now(timezone.utc)
    for i in ids:
        CampagnaCasella.objects.get_or_create(campagna=c, casella_id=i, defaults={"aggiunta_il": ora})
    return [x.indirizzo for x in pool.caselle_invio(c)]


def crea(*, utente, codice: str, titolo: str, richiedente, casella, pubblica: bool = False,
         tipo: str | None = None, limiti: dict | None = None, descrizione: str | None = None,
         ident_esterno: str | None = None, attore: str | None = None, categoria=None,
         caselle_invio=None, casella_ricezione=None) -> Campagna:
    """Campagna in bozza (CAM-R01). Chiunque può crearne di pubbliche (D-11); casella e richiedente suoi.
    ``categoria``: categoria di richiesta (``codice`` o ``codice@n``, 17 CAT-R10); senza ``tipo`` vale il suo.
    ``caselle_invio``: altre caselle di invio del pool (CAM-R03b); ``casella_ricezione``: domicilio digitale per le
    risposte (CAM-R03c), altrimenti quella dell'istanza o la casella di invio della pratica."""
    if richiedente.utente_id != utente.id:
        raise CampagnaNonAmmessa("il richiedente non appartiene all'utente")
    casella = _casella_del(richiedente, casella, ruolo="invio")
    ricezione = _casella_del(richiedente, casella_ricezione, ruolo="ricezione") if casella_ricezione else None
    cv = categoria_della(categoria, tipo)
    tipo = tipo or (cv.dati.get("tipo_accesso") if cv else None) or "generalizzato"
    tv = pdf_mod.template_versione(seguiti.TIPO_TEMPLATE[tipo])
    with transaction.atomic():
        c = Campagna.objects.create(codice=codice, ident_esterno=ident_esterno, titolo=titolo, descrizione=descrizione,
                                    pubblica=pubblica, creata_da=utente, richiedente=richiedente, casella=casella,
                                    casella_ricezione=ricezione,
                                    template_versione=tv, categoria_versione=cv, limiti=valida_limiti(limiti),
                                    creata_il=datetime.now(timezone.utc))
        invio = _imposta_pool(c, caselle_invio)
        _ev("campagna.creata", c, attore=attore or f"utente:{utente.id}",
            dati={"titolo": titolo, "pubblica": pubblica, "limiti": c.limiti,
                  **({"caselle_invio": invio} if len(invio) > 1 else {}),
                  **({"casella_ricezione": ricezione.indirizzo} if ricezione else {}),
                  **({"categoria": f"{cv.categoria.codice}@{cv.versione}"} if cv else {})})
    return c


CAMPI_MODIFICABILI = ("titolo", "descrizione", "pubblica", "limiti", "ident_esterno", "casella", "categoria_richiesta",
                      "caselle_invio", "casella_ricezione")


def modifica(c: Campagna, campi: dict, *, attore: str) -> Campagna:
    """07 § 4.2 (PATCH): solo in ``bozza`` o ``prova_a_secco``; una modifica riporta a ``bozza`` (la prova
    va ripetuta, CAM-R12). Stessi controlli della creazione: limiti più stretti (CAM-R05), casella del richiedente."""
    ignoti = set(campi) - set(CAMPI_MODIFICABILI)
    if ignoti:
        raise CampagnaNonAmmessa(f"campi non modificabili: {sorted(ignoti)}")
    with transaction.atomic():  # IMMEDIATE: stato letto e aggiornato sotto lo stesso lock
        c.refresh_from_db()
        if c.stato not in ("bozza", "prova_a_secco"):
            raise CampagnaNonAmmessa(f"si modifica solo in bozza o dopo la prova a secco (stato {c.stato})")
        nuovi = dict(campi)
        if "limiti" in nuovi:
            nuovi["limiti"] = valida_limiti(nuovi["limiti"])
        if "casella" in nuovi:
            nuovi["casella"] = _casella_del(c.richiedente, nuovi["casella"], ruolo="invio")
        if "casella_ricezione" in nuovi:
            v = nuovi["casella_ricezione"]
            nuovi["casella_ricezione"] = _casella_del(c.richiedente, v, ruolo="ricezione") if v else None
        pool_prima = [x.id for x in pool.caselle_invio(c)]
        altre = nuovi.pop("caselle_invio", None)
        if altre is not None or "casella" in nuovi:
            if "casella" in nuovi:
                c.casella = nuovi["casella"]
            _imposta_pool(c, altre if altre is not None else [x.casella for x in c.pool.all()])
        pool_dopo = [x.id for x in pool.caselle_invio(c)]
        if "categoria_richiesta" in nuovi:  # 17 CAT-R10: cambiarla invalida la prova (CAM-R12), le righe restano
            nuovi["categoria_versione"] = categoria_della(nuovi.pop("categoria_richiesta"), tipo_accesso(c))
        if not nuovi.get("titolo", c.titolo):
            raise CampagnaNonAmmessa("il titolo non può essere vuoto")
        c.refresh_from_db(fields=["casella"])
        cambiati = {k: v for k, v in nuovi.items() if getattr(c, k) != v}
        if pool_dopo != pool_prima:
            cambiati["caselle_invio"] = None
        if not cambiati:
            return c
        for k, v in cambiati.items():
            if k != "caselle_invio":
                setattr(c, k, v)
        stato_prima = c.stato
        c.stato = "bozza"
        c.save(update_fields=[*(k for k in cambiati if k != "caselle_invio"), "stato"])
        if "caselle_invio" in cambiati:
            cambiati["caselle_invio"] = [x.indirizzo for x in pool.caselle_invio(c)]
        _ev("campagna.modificata", c, attore=attore,
            dati={"campi": sorted(cambiati), "stato_prima": stato_prima,
                  **{k: (getattr(v, "indirizzo", None) if k in ("casella", "casella_ricezione") else v)
                     for k, v in cambiati.items()
                     if k in ("titolo", "pubblica", "limiti", "casella", "casella_ricezione", "caselle_invio")},
                  **({"categoria": f"{v.categoria.codice}@{v.versione}" if v else None}
                     if (v := cambiati.get("categoria_versione", False)) is not False else {})})
    return c


# ---------------------------------------------------------------- righe

def righe_da_csv(testo: str) -> list[dict]:
    """CSV UTF-8: ``codice_ipa`` più colonne libere; ``documenti`` separati da «;», ``cig`` diventa un documento,
    ``parametri_json`` (04 CAM-R01) si fonde con le altre colonne."""
    righe = []
    for r in csv.DictReader(io.StringIO(testo.lstrip("﻿"))):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        try:
            extra = json.loads(r.pop("parametri_json") or "{}") if "parametri_json" in r else {}
        except ValueError as e:
            raise CampagnaNonAmmessa(f"riga {len(righe) + 2}: parametri_json non valido ({e})") from e
        if not isinstance(extra, dict):
            raise CampagnaNonAmmessa(f"riga {len(righe) + 2}: parametri_json deve essere un oggetto")
        righe.append({**{k: v for k, v in r.items() if v != ""}, **extra})
    return righe


def righe_da_filtri(*, categoria: str | None = None, regione: str | None = None,
                    codici: list[str] | None = None) -> list[dict]:
    """Elenco enti da IndicePA (copia locale): categoria e/o regione, solo enti presenti con PEC."""
    q = Ente.objects.filter(cessato_il__isnull=True).exclude(pec_istituzionale__isnull=True).exclude(pec_istituzionale="")
    if categoria:
        q = q.filter(categoria_ipa__iexact=categoria)
    if regione:
        q = q.filter(regione__iexact=regione)
    if codici:
        q = q.filter(codice_ipa__in=codici)
    return [{"codice_ipa": c} for c in q.order_by("codice_ipa").values_list("codice_ipa", flat=True)]


COLONNE_CONTRATTO = ("codice_ipa", "documenti", "cig", "oggetto_gara", "anno_gara")


def _documenti(r: dict) -> list[str]:
    """Tipi di documento espliciti della riga (``documenti``: elenco o testo separato da «;»)."""
    docs = r.get("documenti") or []
    if isinstance(docs, str):
        docs = [d.strip() for d in docs.split(";") if d.strip()]
    return [str(d).strip() for d in docs if str(d).strip()]


def _cig(r: dict) -> list[str]:
    cig = r.get("cig") or []
    if isinstance(cig, str):
        cig = cig.replace(";", ",").split(",")
    return [str(x).strip() for x in cig if str(x).strip()]


def _documento_dei_cig(contratti: list[dict]) -> str:
    """Senza categoria né documenti propri: **un** tipo di documento per tutti i CIG dell'ente (CAM-R04)."""
    if len(contratti) == 1:
        k = contratti[0]
        return f"Contratto e atti del CIG {k['cig']}" + (f" ({k['oggetto']})" if k.get("oggetto") else "")
    return "Contratto e atti relativi ai CIG " + ", ".join(k["cig"] for k in contratti)


def limiti_della(c: Campagna) -> dict:
    """Limiti effettivi: quelli della campagna sopra i default d'istanza (le campagne create prima di
    CAM-R04b non hanno ``cig_per_richiesta`` né ``tipi_documento_per_richiesta``). Per il limite per dominio
    vale il più stretto fra istanza e campagna: un ``None`` salvato nella campagna non spegne un limite
    acceso dopo nell'istanza (LIM-R07)."""
    ist = limiti_istanza()
    lim = {**ist, **(c.limiti or {})}
    valori = [v for v in (ist["invii_giorno_dominio"], lim["invii_giorno_dominio"]) if v]
    lim["invii_giorno_dominio"] = min(valori) if valori else None
    return lim


def carica_righe(c: Campagna, righe: list[dict], *, variabili_comuni: dict | None = None,
                 attore: str = "sistema") -> dict:
    """CAM-R02..R04b, API-R13: valida ogni riga, accorpa le righe dello stesso ente in una pratica (≤ 5 tipi
    di documento, ≤ 10 CIG, ciascuno con gli stessi tipi), scarta con motivo. Ricaricare sostituisce l'elenco
    (solo prima dell'approvazione)."""
    if c.stato not in ("bozza", "prova_a_secco"):
        raise CampagnaNonAmmessa(f"righe modificabili solo in bozza (stato {c.stato})")
    lim = limiti_della(c)
    max_tipi, max_cig = lim["tipi_documento_per_richiesta"], lim["cig_per_richiesta"]
    comuni = dict(variabili_comuni or {})
    cv = c.categoria_versione
    base = cat_mod.variabili_base(cv) if cv else {}
    enti = {e.codice_ipa.lower(): e for e in
            Ente.objects.filter(codice_ipa__in={str(r.get("codice_ipa", "")).strip() for r in righe})}
    per_ente: dict[int, dict] = {}
    scartate = []
    for n, r in enumerate(righe, start=1):
        codice = str(r.get("codice_ipa", "")).strip()
        e = enti.get(codice.lower())
        motivo = ("ente_sconosciuto" if e is None else "ente_inattivo" if e.cessato_il
                  else "ente_senza_pec" if not e.pec_istituzionale else None)
        docs = _documenti(r) or _documenti(comuni)
        cig = _cig(r) or _cig(comuni)
        # 17 CAT-R11: senza documenti propri la riga usa quelli della categoria, composti dopo l'accorpamento;
        # senza categoria servono documenti propri o almeno un CIG
        if motivo is None and cv is None and not docs and not cig:
            motivo = "variabili_non_valide"
        if motivo is None:
            try:
                var_riga = cat_mod.normalizza_riga({k: v for k, v in {**comuni, **r}.items()
                                                    if k not in COLONNE_CONTRATTO})
            except cat_mod.CategoriaNonValida as ex:
                motivo = f"variabili_non_valide: {ex}"
        if motivo:
            scartate.append({"riga": n, "codice_ipa": codice, "motivo": motivo})
            continue
        acc = per_ente.setdefault(e.id, {"ente": e, "riga": n, "righe": [], "documenti": [], "contratti": {},
                                         "da_categoria": False, "variabili": {**base, **var_riga}})
        acc["righe"].append(n)
        if docs:
            acc["documenti"] += [d for d in docs if d not in acc["documenti"]]
        else:
            acc["da_categoria"] = cv is not None
            acc["variabili"].update({k: v for k, v in var_riga.items() if k not in acc["variabili"]})
        oggetto = r.get("oggetto_gara") or comuni.get("oggetto_gara")
        anno = r.get("anno_gara") or comuni.get("anno_gara")
        for x in cig:  # CAM-R04b: un contratto per CIG, con oggetto e anno se la riga li porta
            k = acc["contratti"].setdefault(x, {"cig": x})
            if oggetto and not k.get("oggetto"):
                k["oggetto"] = str(oggetto).strip()
            if anno and not k.get("anno"):
                k["anno"] = str(anno).strip()
    for acc in list(per_ente.values()):  # documenti della categoria con i CIG di tutte le righe dello stesso ente
        contratti = list(acc["contratti"].values())
        cig = [k["cig"] for k in contratti]
        if cig:
            acc["variabili"]["cig"] = cig
            acc["variabili"]["contratti"] = contratti
            acc["variabili"].setdefault("riferimento", "CIG " + ", ".join(cig))
        try:
            if acc["da_categoria"]:
                acc["documenti"] += [d for d in cat_mod.componi_documenti(cv, {**acc["variabili"], "cig": cig})
                                     if d not in acc["documenti"]]
            elif cv is None and cig:  # senza categoria: un solo tipo di documento per tutti i CIG
                d = _documento_dei_cig(contratti)
                if d not in acc["documenti"]:
                    acc["documenti"].append(d)
        except cat_mod.CategoriaNonValida as ex:
            scartate.append({"riga": acc["riga"], "codice_ipa": acc["ente"].codice_ipa,
                             "motivo": f"variabili_non_valide: {ex}"})
            del per_ente[acc["ente"].id]
    with transaction.atomic():
        c.righe.all().delete()
        for s in scartate:
            CampagnaRiga.objects.create(campagna=c, numero_riga=s["riga"], ente=enti.get(s["codice_ipa"].lower()),
                                        codice_ipa_origine=s["codice_ipa"], variabili={},
                                        esito_validazione=s["motivo"].split(":")[0])
        accettate = {}
        for acc in per_ente.values():
            n_tipi, n_cig = len(acc["documenti"]), len(acc["contratti"])
            # CAM-R04/R04b: si contano i TIPI di documento (≤ 5) e i CIG (≤ 10); mai spezzare in più pratiche
            troppo = (f"{n_tipi} tipi di documento, massimo {max_tipi}" if n_tipi > max_tipi
                      else f"{n_cig} CIG, massimo {max_cig}" if n_cig > max_cig else None)
            if not troppo and lim.get("richiesta_singola") and (n_tipi != 1 or n_cig > 1):  # CAM-R04c
                troppo = f"richiesta singola: {n_tipi} tipi di documento e {n_cig} CIG, ammessi 1 tipo e al massimo 1 CIG"
            var = {**acc["variabili"], "documenti": acc["documenti"], "righe": acc["righe"]}
            CampagnaRiga.objects.create(campagna=c, numero_riga=acc["riga"], ente=acc["ente"],
                                        codice_ipa_origine=acc["ente"].codice_ipa, variabili=var,
                                        esito_validazione="variabili_non_valide" if troppo else "ok")
            if troppo:
                scartate.append({"riga": acc["riga"], "codice_ipa": acc["ente"].codice_ipa,
                                 "motivo": f"variabili_non_valide: {troppo}"})
            else:
                accettate[acc["ente"].codice_ipa] = (len(acc["righe"]), n_tipi, n_cig)
        if c.stato != "bozza":  # CAM-R12: cambiare le righe invalida la prova
            Campagna.objects.filter(id=c.id).update(stato="bozza")
            c.stato = "bozza"
        _ev("campagna.righe_caricate", c, attore=attore,
            dati={"righe": len(righe), "pratiche": len(accettate), "scartate": len(scartate)})
    cal = calendario(c)
    return {"righe_accettate": sum(v[0] for v in accettate.values()),
            "scartate": sorted(scartate, key=lambda s: s["riga"]),
            "enti": {k: {"pratiche": 1, "righe_accorpate": v[0], "tipi_documento": v[1], "cig": v[2],
                         "data_prevista": cal["date"].get(k)}
                     for k, v in accettate.items()}}


# ---------------------------------------------------------------- calendario (04 § 4-6, simulato)

def _ultimi_slot(enti_ids, pec) -> tuple[dict, dict]:
    per_ente = dict(SlotInvio.objects.filter(ente_id__in=enti_ids).values("ente_id")
                    .annotate(g=Max("giorno")).values_list("ente_id", "g"))
    per_pec = dict(SlotInvio.objects.filter(pec_norm__in=pec).values("pec_norm")
                   .annotate(g=Max("giorno")).values_list("pec_norm", "g"))
    return per_ente, per_pec


def enti_con_singola_inviata(enti_ids) -> set:
    """CAM-R04d: enti che hanno già avuto (slot di invio) una richiesta di una campagna con ``richiesta_singola``."""
    singole = [x.id for x in Campagna.objects.only("id", "limiti") if (x.limiti or {}).get("richiesta_singola")]
    if not singole:
        return set()
    return set(SlotInvio.objects.filter(ente_id__in=list(enti_ids), pratica__campagna_id__in=singole)
               .values_list("ente_id", flat=True))


def calendario(c: Campagna, oggi: date | None = None) -> dict:
    """Data prevista per ogni ente (API-R14): calcolata, mai riservata (CAM-R11). Con ``prima_richiesta_singola``
    (CAM-R04d) gli enti che non hanno ancora avuto la richiesta singola restano senza data, fra gli slittati."""
    oggi = oggi or giorno_roma(datetime.now(timezone.utc))
    lim = limiti_della(c)
    n = lim["giorni_fra_richieste_per_ente"]
    righe = list(c.righe.filter(esito_validazione="ok").select_related("ente").order_by("numero_riga"))
    if c.pratiche.exists():  # dopo l'avvio contano solo le pratiche non ancora in coda
        aperte = set(c.pratiche.filter(stato="bozza").values_list("ente_id", flat=True))
        righe = [r for r in righe if r.ente_id in aperte]
    in_attesa = {}
    if lim.get("prima_richiesta_singola"):
        ok = enti_con_singola_inviata(r.ente_id for r in righe)
        in_attesa = {r.ente.codice_ipa: "in attesa della richiesta singola (CAM-R04d)" for r in righe if r.ente_id not in ok}
        righe = [r for r in righe if r.ente_id in ok]
    pec = {r.ente.pec_istituzionale.lower() for r in righe}
    per_ente, per_pec = _ultimi_slot([r.ente_id for r in righe], pec)
    capacita = min(lim["invii_giorno_campagna"], pool.capacita_pool(c, lim.get("finestra_oraria")))
    lim_dom = lim["invii_giorno_dominio"]  # None = nessun limite per dominio (LIM-05 disattivo)
    da_fare = list(righe)
    date_, slittati, per_dominio = {}, dict(in_attesa), Counter()
    g, primo, giorni = oggi, None, 0
    while da_fare and giorni < 3660:
        giorni += 1
        if giorno_utile(g):
            settimana = 0 if primo is None else (g - primo).days // 7
            budget = min(RAMPA[min(settimana, len(RAMPA) - 1)], capacita)
            dominio_oggi, resto = Counter(), []
            for r in da_fare:
                e = r.ente
                ultimo = max([x for x in (per_ente.get(e.id), per_pec.get(e.pec_istituzionale.lower())) if x],
                             default=None)
                dom = e.dominio_pec or ""
                if budget <= 0 or (ultimo and (g - ultimo).days < n) or (lim_dom and dominio_oggi[dom] >= lim_dom):
                    if ultimo and (g - ultimo).days < n and e.codice_ipa not in slittati:
                        slittati[e.codice_ipa] = f"ente già contattato il {ultimo.isoformat()} (1 ogni {n} giorni)"
                    resto.append(r)
                    continue
                date_[e.codice_ipa] = g.isoformat()
                per_dominio[dom] += 1
                dominio_oggi[dom] += 1
                per_ente[e.id] = per_pec[e.pec_istituzionale.lower()] = g
                budget -= 1
                primo = primo or g
            da_fare = resto
        g += timedelta(days=1)
    # carico per dominio: sempre come informazione; vincolo (giorni minimi) solo se LIM-05 è attivo
    dom, quanti = per_dominio.most_common(1)[0] if per_dominio else ("", 0)
    return {"date": date_, "slittati": slittati, "prima": min(date_.values(), default=None),
            "ultima": max(date_.values(), default=None),
            "collo_dominio": {"dominio": dom, "pratiche": quanti, "limite": lim_dom,
                              "giorni_minimi": (math.ceil(quanti / lim_dom) if quanti else 0) if lim_dom else None}}


def data_prevista_ente(ente, pec: str | None = None, oggi: date | None = None) -> str:
    """Primo giorno utile in cui l'ente (o la sua PEC) è libero da N giorni (API-R14, MCP-R20c): calcolata,
    non riservata, e senza dire chi lo ha contattato."""
    oggi = oggi or giorno_roma(datetime.now(timezone.utc))
    pec = (pec or ente.pec_istituzionale or "").lower()
    per_ente, per_pec = _ultimi_slot([ente.id], {pec})
    ultimo = max([x for x in (per_ente.get(ente.id), per_pec.get(pec)) if x], default=None)
    g = max(oggi, ultimo + timedelta(days=_n_giorni())) if ultimo else oggi
    for _ in range(400):
        if giorno_utile(g):
            break
        g += timedelta(days=1)
    return g.isoformat()


# ---------------------------------------------------------------- prova a secco (CAM-R10..R12)

def impronta(c: Campagna) -> str:
    """sha256 di template e righe: ogni cambio invalida la prova (CAM-R12)."""
    righe = list(c.righe.order_by("numero_riga").values_list("codice_ipa_origine", "esito_validazione", "variabili"))
    dati = {"template": c.template_versione.corpo_blob_id, "limiti": c.limiti, "richiedente": c.richiedente_id,
            "casella": c.casella_id, "righe": righe}
    if c.categoria_versione_id:  # 17 CAT-R10: cambiare categoria invalida la prova
        dati["categoria"] = c.categoria_versione.sha256
    if c.pool.exists():  # CAM-R03b: cambiare il pool invalida la prova
        dati["caselle_invio"] = [x.id for x in pool.caselle_invio(c)]
    if c.casella_ricezione_id:  # CAM-R03c
        dati["casella_ricezione"] = c.casella_ricezione_id
    return hashlib.sha256(json.dumps(dati, sort_keys=True, default=str).encode()).hexdigest()


def prova_a_secco(c: Campagna, *, attore: str = "sistema", oggi: date | None = None) -> dict:
    """Tutto tranne inviare: via valida, testo di ogni pratica con sha256, calendario previsto, rapporto.
    Non scrive slot né messaggi; scrive solo l'evento con il rapporto nell'archivio (CAM-R11)."""
    c.refresh_from_db()
    if c.stato not in ("bozza", "prova_a_secco"):
        raise CampagnaNonAmmessa(f"prova a secco solo prima dell'approvazione (stato {c.stato})")
    oggi = oggi or giorno_roma(datetime.now(timezone.utc))
    errori, testi = [], []
    righe = list(c.righe.select_related("ente").order_by("numero_riga"))
    ok = [r for r in righe if r.esito_validazione == "ok"]
    if not ok:
        errori.append("nessuna riga valida")
    tipo = c.template_versione.template.tipo
    try:
        v = pdf_mod.via(SimpleNamespace(richiedente=c.richiedente, casella=c.casella), oggi)
    except pdf_mod.ViaNonValida as e:
        v = None
        errori.append(str(e))
    if v is not None:
        for r in ok:
            finta = SimpleNamespace(codice="ACO-PROVA", ente=r.ente, pec_destinatario=r.ente.pec_istituzionale,
                                    casella=c.casella, variabili=r.variabili, campagna=c,
                                    richiedente_id=c.richiedente_id)
            try:
                ctx = pdf_mod.contesto(finta, v)
                ctx["allegati_testo"] = "come da elenco"
                t = pdf_mod.rendi(tipo, ctx, c.template_versione.versione)
                testi.append({"codice_ipa": r.ente.codice_ipa, "sha256_testo": hashlib.sha256(t.encode()).hexdigest(),
                              **({"testo": t} if len(testi) < 5 else {})})
            except Exception as e:  # una riga che non si compone blocca la prova, con il motivo
                errori.append(f"{r.ente.codice_ipa}: {e}")
    cal = calendario(c, oggi)
    giorni = limiti_istanza()["giorni_fra_richieste_per_ente"]
    rapporto = {
        "campagna": c.codice, "eseguita_il": datetime.now(timezone.utc).isoformat(), "impronta": impronta(c),
        "esito": "errore" if errori else "ok", "errori": errori,
        "righe_ok": len(ok), "scartate": [{"riga": r.numero_riga, "codice_ipa": r.codice_ipa_origine,
                                          "motivo": r.esito_validazione} for r in righe if r.esito_validazione != "ok"],
        "calendario": [{"codice_ipa": r.ente.codice_ipa, "denominazione": r.ente.denominazione,
                        "pec": r.ente.pec_istituzionale, "data_prevista": cal["date"].get(r.ente.codice_ipa),
                        "slittato": cal["slittati"].get(r.ente.codice_ipa)} for r in ok],
        "prima_data": cal["prima"], "ultima_data": cal["ultima"], "collo_dominio": cal["collo_dominio"],
        "pratiche": testi,
        # 17 CAT-R25: le tre causali di rigetto (massiva, onerosa, elaborazione), riga per riga, con gli avvisi
        "verifiche": ragionevolezza.riassumi([ragionevolezza.valuta(r.variabili or {}, giorni_fra_richieste=giorni)
                                             for r in ok]) if tipo == "richiesta_generalizzato" else None,
    }
    blob = archivio.salva(json.dumps(rapporto, ensure_ascii=False, indent=1).encode(), tipo_mime="application/json",
                          nome_origine=f"prova-{c.codice}.json", privato=True, contiene_dati_personali=True)
    with transaction.atomic():
        _ev("campagna.prova_a_secco", c, attore=attore, blob=blob,
            dati={"esito": rapporto["esito"], "impronta": rapporto["impronta"], "righe_ok": len(ok),
                  "scartate": len(rapporto["scartate"]), "prima_data": cal["prima"], "ultima_data": cal["ultima"],
                  "errori": errori[:20], "verifiche": rapporto["verifiche"]})
        nuovo = "prova_a_secco" if not errori else "bozza"
        Campagna.objects.filter(id=c.id).update(stato=nuovo)
        c.stato = nuovo
    rapporto["rapporto_sha256"] = blob.sha256
    return rapporto


def anteprima_pdf(c: Campagna, codice_ipa: str, *, oggi: date | None = None) -> pdf_mod.Generato:
    """PDF che partirebbe per un ente della campagna, con codice ``ACO-PROVA``: niente blob, eventi, slot.
    Solo dopo una prova a secco riuscita; fac-simile senza firma né documento d'identità (FIR-R12, RICH-R22)."""
    if c.stato != "prova_a_secco":
        raise CampagnaNonAmmessa(f"anteprima solo in prova_a_secco (stato: {c.stato})")
    r = (c.righe.select_related("ente").filter(ente__codice_ipa__iexact=codice_ipa, esito_validazione="ok")
         .first())
    if r is None:
        raise CampagnaNonAmmessa(f"ente {codice_ipa} non fra le righe valide della campagna")
    finta = SimpleNamespace(id=None, codice="ACO-PROVA", ente=r.ente, ente_id=r.ente_id, campagna_id=c.id,
                            pec_destinatario=r.ente.pec_istituzionale, richiedente=c.richiedente,
                            casella=c.casella, variabili=r.variabili, campagna=c)
    tv = c.template_versione
    return pdf_mod.genera(finta, tv.template.tipo, oggi=oggi, salva=False, facsimile=True, tv=tv)


def ultima_prova(c: Campagna) -> Evento | None:
    return Evento.objects.filter(campagna_id=c.id, tipo="campagna.prova_a_secco").order_by("-id").first()


# ---------------------------------------------------------------- approvazione, avvio, sospensione

MEZZI_APPROVAZIONE = ("web", "cli")  # 07 § 4.2, API-R22: mai da token API né da MCP


def approva(c: Campagna, utente, *, mezzo: str) -> Campagna:
    """``prova_a_secco → approvata`` dal proprietario, da sessione web o dalla CLI locale (stessa persona)."""
    if mezzo not in MEZZI_APPROVAZIONE:
        raise PermissionError("l'approvazione si fa solo da sessione web o CLI locale, non da token o MCP")
    c.refresh_from_db()
    if c.creata_da_id != utente.id:
        raise PermissionError("approva solo chi ha creato la campagna (07 § 5.2)")
    if c.stato != "prova_a_secco":
        raise CampagnaNonAmmessa(f"serve una prova a secco riuscita (stato {c.stato})")
    p = ultima_prova(c)
    if (p is None or p.dati.get("esito") != "ok" or p.dati.get("impronta") != impronta(c)
            or datetime.now(timezone.utc) - p.avvenuto_il > VALIDITA_PROVA):
        Campagna.objects.filter(id=c.id).update(stato="bozza")
        raise CampagnaNonAmmessa("prova a secco scaduta o non più valida: ripetila (CAM-R12)")
    with transaction.atomic():
        _ev("campagna.approvata", c, attore=f"utente:{utente.id}", utente=utente,
            dati={"mezzo": mezzo, "impronta": p.dati["impronta"], "prova_evento": p.id})
        c.stato, c.approvata_il = "approvata", datetime.now(timezone.utc)
        c.save(update_fields=["stato", "approvata_il"])
    return c


def avvia(c: Campagna, *, attore: str, nota: str | None = None) -> Campagna:
    """``approvata → in_invio`` (crea le pratiche in bozza) o ripresa manuale ``sospesa → in_invio`` con nota
    (SCH-R42). Non invia nulla: il giro dello scheduler mette in coda con i limiti."""
    c.refresh_from_db()
    if c.stato == "sospesa":
        if not nota:
            raise CampagnaNonAmmessa("la ripresa richiede una nota (SCH-R42)")
        with transaction.atomic():
            if not Campagna.objects.filter(id=c.id, stato="sospesa").update(stato="in_invio", motivo_sospensione=None):
                raise CampagnaNonAmmessa("campagna non più sospesa")
            # SCH-R22: si riparte dal passo di rampa precedente a quello raggiunto
            passo = max(0, passo_rampa(c, datetime.now(timezone.utc)) - 1)
            _ev("campagna.ripresa", c, attore=attore, dati={"nota": nota, "passo_rampa": passo})
        c.refresh_from_db()
        return c
    tipo = tipo_accesso(c)
    with transaction.atomic():
        if not Campagna.objects.filter(id=c.id, stato="approvata").update(stato="in_invio"):
            c.refresh_from_db()
            raise CampagnaNonAmmessa(f"si avvia solo una campagna approvata (stato {c.stato})")
        for r in c.righe.filter(esito_validazione="ok", pratica__isnull=True).select_related("ente"):
            p = crea_pratica(campagna=c, ente=r.ente, richiedente=c.richiedente, casella=c.casella,
                             template_versione=c.template_versione, tipo_accesso=tipo, oggetto=c.titolo,
                             variabili=r.variabili, pec_destinatario=r.ente.pec_istituzionale,
                             motivo_instradamento="pec IndicePA", attore=attore)
            CampagnaRiga.objects.filter(id=r.id).update(pratica=p)
        _ev("campagna.avviata", c, attore=attore, dati={"pratiche": c.pratiche.count()})
    c.refresh_from_db()
    return c


def sospendi(c: Campagna, motivo: str, *, attore: str, cifre: dict | None = None) -> Campagna:
    """SCH-R40/R41: niente nuovi invii; i seguiti continuano. Revisione al proprietario."""
    with transaction.atomic():
        c.refresh_from_db()
        if c.stato != "in_invio":
            raise CampagnaNonAmmessa(f"si sospende solo una campagna in invio (stato {c.stato})")
        _ev("campagna.sospesa", c, attore=attore, dati={"motivo": motivo, **(cifre or {})})
        Campagna.objects.filter(id=c.id).update(stato="sospesa", motivo_sospensione=motivo)
        Revisione.objects.create(tipo="campagna_sospesa", campagna=c, motivo=motivo,
                                 aperta_il=datetime.now(timezone.utc))
    c.refresh_from_db()
    return c


def controlla_irragionevolezza(c: Campagna, ora: datetime | None = None) -> dict | None:
    """SCH-R40: dinieghi per irragionevolezza o carico > 2 % delle risposte classificate (30 giorni, ≥ 50),
    sotto 50 risposte basta il secondo. Contano solo le interpretazioni applicate o umane (non le proposte)."""
    ora = ora or datetime.now(timezone.utc)
    q = (Interpretazione.objects.filter(messaggio__pratica__campagna=c, creata_il__gte=ora - timedelta(days=30))
         .filter(applicata=True) | Interpretazione.objects.filter(
             messaggio__pratica__campagna=c, creata_il__gte=ora - timedelta(days=30), autore__isnull=False))
    per_messaggio = {}
    for i in q.order_by("id"):
        per_messaggio[i.messaggio_id] = i  # l'ultima vale (correzione umana dopo la proposta)
    totale = len(per_messaggio)
    irr = sum(1 for i in per_messaggio.values() if i.tipo in ("diniego", "diniego_parziale")
              and MOTIVI_IRRAGIONEVOLEZZA & set(i.dati.get("motivi_diniego") or []))
    soglia = (c.limiti or {}).get("soglia_irragionevolezza", 0.02)
    supera = irr / totale > soglia if totale >= 50 else irr >= 2
    cifre = {"risposte_classificate": totale, "dinieghi_irragionevolezza": irr, "soglia": soglia}
    if supera and c.stato == "in_invio":
        sospendi(c, f"dinieghi per irragionevolezza: {irr} su {totale}", attore="sistema", cifre=cifre)
        return cifre
    return None


# ---------------------------------------------------------------- giro dello scheduler (SCH-R02)

def _oggi_inizio(ora):
    from aco.pec.finestra import ROMA
    return datetime.combine(giorno_roma(ora), datetime.min.time(), tzinfo=ROMA)


def _accodate_oggi(ora: datetime, **filtro):
    """Pratiche messe in coda oggi (Europe/Rome), dall'evento di T02."""
    ev = Evento.objects.filter(tipo="pratica.stato_cambiato", dati__a="in_coda",
                               avvenuto_il__gte=_oggi_inizio(ora), **filtro)
    return Pratica.objects.filter(id__in=ev.values("pratica_id"))


def passo_rampa(c: Campagna, ora: datetime) -> int:
    """Indice in RAMPA: settimane dal primo invio, o dall'ultima ripresa più il passo salvato (SCH-R22).
    [Aperto SCH-R21: l'avanzamento non controlla ancora anomalie < 5 % e consegne ≥ 80 %.]"""
    ripresa = (Evento.objects.filter(campagna_id=c.id, tipo="campagna.ripresa").order_by("-id")
               .values_list("avvenuto_il", "dati").first())
    if ripresa is not None:
        base, partenza = ripresa[0], int((ripresa[1] or {}).get("passo_rampa", 0))
    else:
        base = (Evento.objects.filter(campagna_id=c.id, tipo="pratica.stato_cambiato", dati__a="in_coda")
                .order_by("id").values_list("avvenuto_il", flat=True).first())
        partenza = 0
    settimane = 0 if base is None else (giorno_roma(ora) - giorno_roma(base)).days // 7
    return min(partenza + settimane, len(RAMPA) - 1)


def tetto_oggi(c: Campagna, ora: datetime) -> int:
    """min(rampa, limite di campagna, capacità delle caselle di invio del pool): invii del giorno intero (SCH-R42)."""
    lim = limiti_della(c)
    return min(RAMPA[passo_rampa(c, ora)], lim["invii_giorno_campagna"],
               pool.capacita_pool(c, lim.get("finestra_oraria")))


def budget_oggi(c: Campagna, ora: datetime) -> int:
    """Tetto di oggi − pratiche della campagna già in coda oggi (SCH-R42, CAM-R03b)."""
    return max(0, tetto_oggi(c, ora) - _accodate_oggi(ora, campagna_id=c.id).count())


def _ente_libero(p: Pratica, oggi: date, n: int) -> bool:
    pec = p.pec_destinatario.lower()
    ultimo = SlotInvio.objects.filter(ente_id=p.ente_id).aggregate(g=Max("giorno"))["g"]
    ultimo_pec = SlotInvio.objects.filter(pec_norm=pec).aggregate(g=Max("giorno"))["g"]
    for u in (ultimo, ultimo_pec):
        if u and (oggi - u).days < n:
            return False
    # una richiesta già in coda (slot non ancora preso) verso lo stesso ente o PEC blocca l'altra
    return not MessaggioPec.objects.filter(tipo="richiesta", direzione="uscita", stato_pec="in_coda",
                                           slot__isnull=True).filter(
        pratica__ente_id=p.ente_id).exists() and not MessaggioPec.objects.filter(
        tipo="richiesta", direzione="uscita", stato_pec="in_coda", slot__isnull=True, a__iexact=pec).exists()


def giro(*, ora: datetime | None = None, per_giro: int | None = None, forza_finestra: bool = False, rng=None) -> dict:
    """Mette in coda le pratiche delle campagne in invio rispettando rampa, limite per ente, per casella e,
    se attivo, per dominio (LIM-05, disattivo di default); distribuisce il residuo di oggi in modo uniforme sui giri
    rimasti nella finestra della campagna, con variazione casuale (SCH-R02.5, D-27), mai sopra il ritmo costante del
    tetto di oggi (SCH-R02.6, D-29). Ogni pratica va alla casella
    del pool con la capacità residua più alta (CAM-R03b). Un ente che slitta non blocca gli altri."""
    import random

    ora = ora or datetime.now(timezone.utc)
    rng = rng or random
    esito = {"accodate": 0, "slittate": 0, "errori": 0}
    oggi = giorno_roma(ora)
    for c in Campagna.objects.filter(stato="in_invio").order_by("id"):
        lim = limiti_della(c)
        finestra = lim.get("finestra_oraria")
        if not forza_finestra and not in_finestra(ora, finestra):
            continue
        budget = budget_oggi(c, ora)
        # SCH-R02.6 (D-29): ritmo costante, mai sopra tetto / giri della finestra (niente raffiche di recupero)
        quota = min(budget, per_giro or quota_giro(budget, ora, finestra, rng, tetto=tetto_oggi(c, ora)))
        caselle = pool.caselle_invio(c)
        lim_dom = lim["invii_giorno_dominio"]
        dominio_oggi = defaultdict(int, Counter(x.rpartition("@")[2].lower() for x in
                                                _accodate_oggi(ora).values_list("pec_destinatario", flat=True)))
        fatte = 0
        bozze = list(c.pratiche.filter(stato="bozza").select_related("ente").order_by("id"))
        singola_ok = (enti_con_singola_inviata({p.ente_id for p in bozze}) if lim.get("prima_richiesta_singola")
                      else None)
        for p in bozze:
            if fatte >= quota:
                break
            if singola_ok is not None and p.ente_id not in singola_ok:  # CAM-R04d: prima la richiesta singola
                esito["slittate"] += 1
                continue
            dom = p.pec_destinatario.rpartition("@")[2].lower()
            if (lim_dom and dominio_oggi[dom] >= lim_dom) or not _ente_libero(p, oggi, lim["giorni_fra_richieste_per_ente"]):
                esito["slittate"] += 1
                continue
            scelta = pool.scegli(caselle, ora, finestra)
            if scelta is None:  # nessuna casella del pool può inviare ora (pausa, sospesa, residuo finito)
                esito["slittate"] += 1
                break
            if p.casella_id != scelta.id:
                Pratica.objects.filter(id=p.id).update(casella=scelta)
                p.casella = scelta
            try:
                g = seguiti.anteprima(p, oggi)
                seguiti.approva(p, g.blob.sha256, attore=f"campagna:{c.codice}")
                seguiti.accoda(p, ora=ora)
            except (pdf_mod.ViaNonValida, seguiti.NonAmmesso) as e:
                esito["errori"] += 1
                from aco.pec import invio

                invio.rinviato(p, "campagna", ora=ora, dettaglio=str(e))
                break  # la via non valida vale per tutta la campagna
            dominio_oggi[dom] += 1
            fatte += 1
        esito["accodate"] += fatte
        if not c.pratiche.exclude(stato__in=("chiusa", "annullata")).exists() and c.pratiche.exists():
            with transaction.atomic():
                _ev("campagna.completata", c)
                Campagna.objects.filter(id=c.id).update(stato="completata")
    return esito


def controlla_tutte(ora: datetime | None = None) -> dict:
    return {c.codice: r for c in Campagna.objects.filter(stato="in_invio")
            if (r := controlla_irragionevolezza(c, ora))}
